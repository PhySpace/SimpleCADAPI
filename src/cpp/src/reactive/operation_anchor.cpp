// Rebind a durable operation id, then select its output entities before walking later history.
#include "scad/reactive/element_ref.hpp"

#include <algorithm>
#include <map>
#include <set>
#include <tuple>

namespace scad::reactive {
namespace {

using Address = std::tuple<std::string, int, Kind, std::string>;

Address address(const TopoRef& ref) {
  return {ref.node_id, ref.output_slot, ref.kind, ref.topo_id};
}

// Boolean history can point through a tag assignment to the original topology owner. Use the
// parent address on the actual witness, never all entities of an upstream operation.
std::vector<ElementAnchor> input_results(const NodePtr& node, const StableAnchor& anchor) {
  std::vector<ElementAnchor> out;
  if (!node->topo_delta)
    return out;
  std::map<std::string, NodePtr> upstream;
  for (const NodePtr& ancestor : upstream_closure({node}))
    upstream.emplace(ancestor->node_id, ancestor);
  std::optional<ElementAnchor> source;
  if (anchor.source) {
    source = locate(node, *anchor.source);
    if (!source)
      return out;
  }
  std::map<std::pair<std::string, int>, std::set<Address>> eligible;
  const auto matches = [&](const TopoRef& parent) {
    const auto found = upstream.find(parent.node_id);
    if (found == upstream.end() || found->second == node || parent.graph_id != node->graph_id)
      return false;
    const NodePtr& input = found->second;
    auto [it, first] = eligible.try_emplace(std::make_pair(parent.node_id, parent.output_slot));
    if (first) {
      if (source) {
        const auto resolved = resolve_by_history(input, *source, parent.output_slot);
        if (resolved.status == RefStatus::Ok)
          for (const auto& ref : resolved.targets)
            it->second.insert(address(ref));
      } else {
        for (const auto& role : anchors_for_role(input, anchor.source_role))
          it->second.emplace(parent.node_id, role.output_slot, role.kind, role.topo_id);
      }
    }
    if (it->second.contains(address(parent)))
      return true;
    if (source || !input->topo_delta || input->topo_delta->entries.empty())
      return false;
    // A transform has no cylinder roles of its own. Trace a single uninterrupted parent
    // back to the role owner. The birth walk stops at splits, merges and new geometry.
    const auto birth = trace_to_birth(input, {parent.node_id, parent.output_slot, parent.kind, parent.topo_id});
    const auto owner = upstream.find(birth.node_id);
    if (owner == upstream.end() || owner->second == input)
      return false;
    const auto roles = anchors_for_role(owner->second, anchor.source_role);
    return std::any_of(roles.begin(), roles.end(), [&](const auto& role) {
      return role.output_slot == birth.output_slot && role.kind == birth.kind && role.topo_id == birth.topo_id;
    });
  };
  std::set<Address> seen;
  for (const TopoEntry& entry : node->topo_delta->entries) {
    if (entry.event == TopoEvent::Deleted || entry.origin_role != anchor.from_input ||
        entry.ref.node_id != node->node_id || entry.ref.kind != anchor.kind ||
        entry.ref.output_slot != anchor.output_slot)
      continue;
    if (std::any_of(entry.parent_refs.begin(), entry.parent_refs.end(), matches) &&
        seen.insert(address(entry.ref)).second)
      out.push_back({node->node_id, entry.ref.output_slot, entry.ref.kind, entry.ref.topo_id});
  }
  return out;
}

}  // namespace

std::vector<ElementAnchor> named_anchors(const NodePtr& within, const StableAnchor& anchor) {
  if (!within || anchor.node.op_id.empty() || anchor.node.graph_id != within->graph_id)
    return {};
  const NodePtr node = pick_by_stable_key(within, anchor.node);
  if (!node || (!anchor.node.op.empty() && anchor.node.op != node->op) || anchor.output_slot < 0 ||
      anchor.output_slot >= node->output_count)
    return {};
  std::vector<ElementAnchor> results;
  if (!anchor.from_input.empty()) {
    NodePtr owner = node;
    while (owner->op.starts_with("apply_tag") && owner->inputs.size() == 1)
      owner = owner->inputs.front();
    results = input_results(owner, anchor);
  } else if (!anchor.role.empty()) {
    results = anchors_for_role(node, anchor.role);
    std::erase_if(results, [&](const auto& r) { return r.kind != anchor.kind || r.output_slot != anchor.output_slot; });
  } else if (!anchor.topo_id.empty()) {
    return {{node->node_id, anchor.output_slot, anchor.kind, anchor.topo_id}};
  }
  if (anchor.role_ordinal < 0)
    return results;
  if (static_cast<std::size_t>(anchor.role_ordinal) >= results.size())
    return {};
  return {results[static_cast<std::size_t>(anchor.role_ordinal)]};
}

}  // namespace scad::reactive

// An address within one evaluated graph. Shapes, sketches and product values share this type.
#pragma once

#include <string>

namespace scad {

struct NodeOutputRef {
  std::string graph_id;
  std::string node_id;
  int output_slot = 0;

  bool operator==(const NodeOutputRef&) const = default;
};

}  // namespace scad

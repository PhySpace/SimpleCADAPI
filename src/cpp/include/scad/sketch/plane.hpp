#pragma once

#include "scad/sketch/sketch.hpp"

namespace scad::sketch_detail {

struct PlaneExpressions {
  std::optional<std::array<Scalar, 3>> origin;
  std::optional<std::array<Scalar, 3>> x_axis;
  std::optional<std::array<Scalar, 3>> y_axis;
};

// Preserve symbolic components alongside the evaluated plane used by Sketch.
Sketch make_sketch_on_plane(const std::optional<std::string>& name, Value plane,
                            const std::optional<std::string>& sketch_id,
                            const PlaneExpressions& expressions);

}  // namespace scad::sketch_detail

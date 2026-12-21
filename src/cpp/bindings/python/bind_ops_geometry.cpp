// Python bindings for the "ops_geometry" area: the non-surface operators of
// simplecadapi/operators/geometry.py, under the Python names, argument names and
// defaults (keyword-only where Python is keyword-only), plus the create_* aliases.
#include <NCollection_IndexedMap.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS_Shape.hxx>
#include "bindings.hpp"

#include "scad/core/tolerance.hpp"
#include "scad/io/brep_region.hpp"

#include <BRepAdaptor_Curve.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopoDS.hxx>
#include <gp_Pnt.hxx>

#include "scad/ops/geometry/geometry.hpp"
#include "scad/ops/geometry/plane.hpp"
#include "scad/ops/geometry/workplanes.hpp"
#include "scad/reactive/registry.hpp"

namespace {

using namespace scad;
using scad::pybind::Angle;
using scad::pybind::AnyOf;
using scad::pybind::Choice;
using scad::pybind::Direction3;
using scad::pybind::Length;
using scad::pybind::Point3;
using scad::pybind::Vector3;
using namespace pybind11::literals;

// Defaults as Python tuples, so help() shows (0, 0, 1) like the Python SDK.
py::tuple origin() {
  return py::make_tuple(0, 0, 0);
}
py::tuple unit_z() {
  return py::make_tuple(0, 0, 1);
}

struct HandednessTag {
  static constexpr auto name = py::detail::const_name("typing.Literal['Right', 'Left']");
};
using Handedness = Choice<HandednessTag>;
// `degree` is read as any number (3.0 included).
struct DegreeTag {
  static constexpr auto name = py::detail::const_name("int | float");
};
// A file path (`os.fspath` reads it).
struct PathTag {
  static constexpr auto name = py::detail::const_name("str | os.PathLike[str]");
};

std::vector<Scalar3> point_list(const std::vector<Point3>& points) {
  return {points.begin(), points.end()};
}

// `degree` takes any number: a bool or a fraction is rejected by the operator itself, with
// its own error, as Python does (bool -> NaN is "not an integer").
double degree_of(const py::object& degree) {
  if (PyBool_Check(degree.ptr()))
    return std::nan("");
  return degree.cast<double>();
}

SplineSpec spline_spec(std::vector<ScalarPoint> control_points, const AnyOf<DegreeTag>& degree,
                       std::optional<ScalarList> knots, std::optional<std::vector<int>> multiplicities,
                       std::optional<ScalarList> weights, bool periodic) {
  return {.control_points = std::move(control_points),
          .degree = degree_of(degree),
          .knots = std::move(knots),
          .multiplicities = std::move(multiplicities),
          .weights = std::move(weights),
          .periodic = periodic};
}

std::string path_text(const py::object& path) {
  return py::str(py::module_::import("os").attr("fspath")(path)).cast<std::string>();
}

void bind_lines(py::module_& m) {
  m.def(
      "make_point_rvertex",
      [](const Length& x, const Length& y, const Length& z) { return make_point_rvertex(x, y, z); }, py::arg("x"),
      py::arg("y"), py::arg("z"), "Create a point in 3D space and return it as a vertex.");
  m.def(
      "make_line_redge",
      [](const Point3& start, const Point3& end, const OptionalString& tag_prefix) {
        return make_line_redge(start, end, tag_prefix);
      },
      py::arg("start"), py::arg("end"), py::kw_only(), py::arg("tag_prefix") = py::none(),
      "Create a straight edge between two points.");
  m.def(
      "make_segment_redge", [](const Point3& start, const Point3& end) { return make_segment_redge(start, end); },
      py::arg("start"), py::arg("end"), "Alias of `make_line_redge` that returns a straight edge.");
  m.def(
      "make_segment_rwire", [](const Point3& start, const Point3& end) { return make_segment_rwire(start, end); },
      py::arg("start"), py::arg("end"), "Create a wire containing a single straight segment.");
  m.def(
      "make_polyline_rwire",
      [](const std::vector<Point3>& points, bool closed) { return make_polyline_rwire(point_list(points), closed); },
      py::arg("points"), py::arg("closed") = false, "Create a polyline wire from a point list.");
}

void bind_circles(py::module_& m) {
  const auto profile = [](auto fn) {
    return [fn](const Point3& center, const Length& radius, const Direction3& normal, OptionalString tag_prefix,
                OptionalString edge_tag) {
      return fn(center, radius, normal, ProfileTags{std::move(tag_prefix), std::move(edge_tag)});
    };
  };
  m.def(
      "make_circle_redge",
      [](const Point3& center, const Length& radius, const Direction3& normal, const OptionalString& tag_prefix) {
        return make_circle_redge(center, radius, normal, tag_prefix);
      },
      py::arg("center"), py::arg("radius"), py::arg("normal") = unit_z(), py::kw_only(),
      py::arg("tag_prefix") = py::none(), "Create a circular edge.");
  m.def("make_circle_rwire", profile(&make_circle_rwire), py::arg("center"), py::arg("radius"),
        py::arg("normal") = unit_z(), py::kw_only(), py::arg("tag_prefix") = py::none(),
        py::arg("edge_tag") = py::none(), "Create a circular wire.");
  m.def("make_circle_rface", profile(&make_circle_rface), py::arg("center"), py::arg("radius"),
        py::arg("normal") = unit_z(), py::kw_only(), py::arg("tag_prefix") = py::none(),
        py::arg("edge_tag") = py::none(), "Create a circular face.");

  m.def(
      "make_ellipse_redge",
      [](const Point3& center, const Length& major, const Length& minor, const Direction3& normal,
         const std::optional<Direction3>& major_direction, const OptionalString& tag_prefix) {
        return make_ellipse_redge(center, major, minor, normal,
                                  major_direction ? std::optional<Scalar3>(*major_direction) : std::nullopt,
                                  tag_prefix);
      },
      py::arg("center"), py::arg("major_radius"), py::arg("minor_radius"), py::arg("normal") = unit_z(), py::kw_only(),
      py::arg("major_direction") = py::none(), py::arg("tag_prefix") = py::none(),
      "Create a full ellipse edge.\n\n``major_direction`` orients the major axis in the ellipse plane; when\n"
      "omitted the plane basis derived from ``normal`` picks it.");
  const auto ellipse = [](auto fn) {
    return [fn](const Point3& center, const Length& major, const Length& minor, const Direction3& normal,
                std::optional<Direction3> major_direction, OptionalString tag_prefix, OptionalString edge_tag) {
      return fn(center, major, minor, normal,
                EllipseOptions{major_direction ? std::optional<Scalar3>(*major_direction) : std::nullopt,
                               std::move(tag_prefix), std::move(edge_tag)});
    };
  };
  m.def("make_ellipse_rwire", ellipse(&make_ellipse_rwire), py::arg("center"), py::arg("major_radius"),
        py::arg("minor_radius"), py::arg("normal") = unit_z(), py::kw_only(), py::arg("major_direction") = py::none(),
        py::arg("tag_prefix") = py::none(), py::arg("edge_tag") = py::none(), "Create an elliptical wire.");
  m.def("make_ellipse_rface", ellipse(&make_ellipse_rface), py::arg("center"), py::arg("major_radius"),
        py::arg("minor_radius"), py::arg("normal") = unit_z(), py::kw_only(), py::arg("major_direction") = py::none(),
        py::arg("tag_prefix") = py::none(), py::arg("edge_tag") = py::none(), "Create an elliptical face.");
}

void bind_rectangles(py::module_& m) {
  const auto rectangle = [](auto fn) {
    return [fn](const Length& width, const Length& height, const Point3& center, const Direction3& normal,
                OptionalString tag_prefix, std::optional<std::vector<std::string>> edge_tags) {
      return fn(width, height, center, normal, RectangleTags{std::move(tag_prefix), std::move(edge_tags)});
    };
  };
  m.def("make_rectangle_rwire", rectangle(&make_rectangle_rwire), py::arg("width"), py::arg("height"),
        py::arg("center") = origin(), py::arg("normal") = unit_z(), py::kw_only(), py::arg("tag_prefix") = py::none(),
        py::arg("edge_tags") = py::none(), "Create a rectangular wire.");
  m.def("make_rectangle_rface", rectangle(&make_rectangle_rface), py::arg("width"), py::arg("height"),
        py::arg("center") = origin(), py::arg("normal") = unit_z(), py::kw_only(), py::arg("tag_prefix") = py::none(),
        py::arg("edge_tags") = py::none(), "Create a rectangular face.");
}

void bind_arcs(py::module_& m) {
  m.def(
      "make_three_point_arc_redge",
      [](const Point3& start, const Point3& middle, const Point3& end) {
        return make_three_point_arc_redge(start, middle, end);
      },
      py::arg("start"), py::arg("middle"), py::arg("end"), "Create an arc edge from three points.");
  m.def(
      "make_three_point_arc_rwire",
      [](const Point3& start, const Point3& middle, const Point3& end) {
        return make_three_point_arc_rwire(start, middle, end);
      },
      py::arg("start"), py::arg("middle"), py::arg("end"), "Create a wire containing an arc defined by three points.");
  // The angles are radians (a plain number), unlike the degrees of the other operations.
  const auto angle_arc = [](auto fn) {
    return [fn](const Point3& center, const Length& radius, const Scalar& start_angle, const Scalar& end_angle,
                const Direction3& normal) { return fn(center, radius, start_angle, end_angle, normal); };
  };
  m.def("make_angle_arc_redge", angle_arc(&make_angle_arc_redge), py::arg("center"), py::arg("radius"),
        py::arg("start_angle"), py::arg("end_angle"), py::arg("normal") = unit_z(),
        "Create an arc edge from a center, radius, and angle range.\n\n"
        "``start_angle`` and ``end_angle`` are in radians, counter-clockwise about ``normal``.");
  m.def("make_angle_arc_rwire", angle_arc(&make_angle_arc_rwire), py::arg("center"), py::arg("radius"),
        py::arg("start_angle"), py::arg("end_angle"), py::arg("normal") = unit_z(),
        "Create a wire containing an arc defined by a center, radius, and angle range.\n\n"
        "``start_angle`` and ``end_angle`` are in radians, counter-clockwise about ``normal``.");
}

void bind_splines(py::module_& m) {
  const auto exact = [](auto fn) {
    return
        [fn](std::vector<ScalarPoint> control_points, const AnyOf<DegreeTag>& degree, std::optional<ScalarList> knots,
             std::optional<std::vector<int>> multiplicities, std::optional<ScalarList> weights, bool periodic) {
          return fn(spline_spec(std::move(control_points), degree, std::move(knots), std::move(multiplicities),
                                std::move(weights), periodic));
        };
  };
  m.def("make_spline_redge", exact(&make_spline_redge), py::kw_only(), py::arg("control_points"), py::arg("degree") = 3,
        py::arg("knots") = py::none(), py::arg("multiplicities") = py::none(), py::arg("weights") = py::none(),
        py::arg("periodic") = false,
        "Create an exact B-spline edge from named control-point parameters.\n\n"
        "Pass sampled curve points through `fit_cubic_bspline_control_points(...)` first,\n"
        "then pass the result fields explicitly as `control_points=...`, `knots=...`,\n"
        "and `multiplicities=...`. `control_points` are poles, not interpolation\n"
        "points; the curve generally does not pass through interior poles.");
  m.def("make_spline_rwire", exact(&make_spline_rwire), py::kw_only(), py::arg("control_points"), py::arg("degree") = 3,
        py::arg("knots") = py::none(), py::arg("multiplicities") = py::none(), py::arg("weights") = py::none(),
        py::arg("periodic") = false, "Create a wire containing one exact B-spline edge.");

  const auto interpolated = [](auto fn) {
    return [fn](std::vector<ScalarPoint> points, bool periodic, const Scalar& tolerance) {
      return fn(SplineInterpolation{std::move(points), periodic, tolerance});
    };
  };
  m.def("make_interpolated_spline_redge", interpolated(&make_interpolated_spline_redge), py::kw_only(),
        py::arg("points"), py::arg("periodic") = false, py::arg("tolerance") = tol::kSplineInterpolation,
        "Interpolate an exact B-spline edge through the supplied points.");
  m.def("make_interpolated_spline_rwire", interpolated(&make_interpolated_spline_rwire), py::kw_only(),
        py::arg("points"), py::arg("periodic") = false, py::arg("tolerance") = tol::kSplineInterpolation,
        "Create a one-edge wire that interpolates the supplied points.");
  m.def("make_periodic_spline_rwire", &make_periodic_spline_rwire, py::kw_only(), py::arg("points"),
        py::arg("tolerance") = tol::kSplineInterpolation,
        "Create a closed periodic spline wire interpolating the supplied points.");
}

void bind_helix(py::module_& m) {
  const auto helix = [](auto fn) {
    return [fn](const Length& pitch, const Length& height, const Length& radius, const Point3& center,
                const Direction3& dir,
                const Handedness& handedness) { return fn(pitch, height, radius, center, dir, handedness.value); };
  };
  m.def("make_helix_redge", helix(&make_helix_redge), py::arg("pitch"), py::arg("height"), py::arg("radius"),
        py::arg("center") = origin(), py::arg("dir") = unit_z(), py::kw_only(), py::arg("handedness") = "Right",
        "Create a helix edge, right- or left-handed.");
  m.def("make_helix_rwire", helix(&make_helix_rwire), py::arg("pitch"), py::arg("height"), py::arg("radius"),
        py::arg("center") = origin(), py::arg("dir") = unit_z(), py::kw_only(), py::arg("handedness") = "Right",
        "Create a helix wire, right- or left-handed.");
}

void bind_wires_and_faces(py::module_& m) {
  m.def("make_wire_from_edges_rwire", &make_wire_from_edges_rwire, py::arg("edges"), py::kw_only(),
        py::arg("tag_prefix") = py::none(), "Create a wire from a list of connected edges.");
  m.def(
      "make_face_from_wire_rface",
      [](const Shape& wire, const Direction3& normal, const OptionalString& tag_prefix) {
        return make_face_from_wire_rface(wire, normal, tag_prefix);
      },
      py::arg("wire"), py::arg("normal") = unit_z(), py::kw_only(), py::arg("tag_prefix") = py::none(),
      "Create a face from a closed wire.");
  m.def(
      "make_face_from_wires_rface",
      [](const Shape& outer, const std::optional<std::vector<Shape>>& inner, const Direction3& normal) {
        return make_face_from_wires_rface(outer, inner.value_or(std::vector<Shape>{}), normal);
      },
      py::arg("outer_wire"), py::arg("inner_wires"), py::arg("normal") = unit_z(),
      "Create a face from one outer closed wire and optional inner closed wires.");
}

void bind_primitives(py::module_& m) {
  m.def(
      "make_box_rsolid",
      [](const Length& width, const Length& height, const Length& depth, const Point3& center,
         OptionalString tag_prefix, OptionalString result_tag, OptionalString bottom, OptionalString top,
         OptionalString front, OptionalString back, OptionalString left, OptionalString right) {
        return make_box_rsolid(width, height, depth, center,
                               BoxTags{std::move(tag_prefix), std::move(result_tag), std::move(bottom), std::move(top),
                                       std::move(front), std::move(back), std::move(left), std::move(right)});
      },
      py::arg("width"), py::arg("height"), py::arg("depth"), py::arg("bottom_face_center") = origin(), py::kw_only(),
      py::arg("tag_prefix") = py::none(), py::arg("result_tag") = py::none(), py::arg("bottom_face_tag") = py::none(),
      py::arg("top_face_tag") = py::none(), py::arg("front_face_tag") = py::none(),
      py::arg("back_face_tag") = py::none(), py::arg("left_face_tag") = py::none(),
      py::arg("right_face_tag") = py::none(),
      "Create a box with native kernel-backed Face topology tags.\n\n"
      "The box extends ``depth`` along the current coordinate-system z_axis\n"
      "starting at the bottom face; ``width`` spans the x_axis and ``height``\n"
      "spans the y_axis.\n\n"
      "Args:\n"
      "    width: Box size along the current coordinate-system x_axis.\n"
      "    height: Box size along the current coordinate-system y_axis.\n"
      "    depth: Box size along the current coordinate-system z_axis.\n"
      "    bottom_face_center: Geometric center of the box's bottom face in the\n"
      "        current coordinate system. The box is centered on this point\n"
      "        along x and y (it spans width/2 and height/2 to each side) and\n"
      "        extends the full ``depth`` upward along the z_axis from this\n"
      "        point's height. It is not a corner; to build a box\n"
      "        occupying x in [0, w], pass ``bottom_face_center=(w/2, h/2, z0)``.");

  const auto axial_tags = [](OptionalString tag_prefix, OptionalString result_tag, OptionalString start_face,
                             OptionalString end_face, OptionalString side_face, OptionalString start_edge,
                             OptionalString end_edge, OptionalString seam_edge) {
    return AxialSolidTags{std::move(tag_prefix), std::move(result_tag), std::move(start_face), std::move(end_face),
                          std::move(side_face),  std::move(start_edge), std::move(end_edge),   std::move(seam_edge)};
  };
  m.def(
      "make_cylinder_rsolid",
      [axial_tags](const Length& radius, const Length& height, const Point3& center, const Direction3& axis,
                   OptionalString tag_prefix, OptionalString result_tag, OptionalString start_face,
                   OptionalString end_face, OptionalString side_face, OptionalString start_edge,
                   OptionalString end_edge, OptionalString seam_edge) {
        return make_cylinder_rsolid(
            radius, height, center, axis,
            axial_tags(std::move(tag_prefix), std::move(result_tag), std::move(start_face), std::move(end_face),
                       std::move(side_face), std::move(start_edge), std::move(end_edge), std::move(seam_edge)));
      },
      py::arg("radius"), py::arg("height"), py::arg("bottom_face_center") = origin(), py::arg("axis") = unit_z(),
      py::kw_only(), py::arg("tag_prefix") = py::none(), py::arg("result_tag") = py::none(),
      py::arg("start_face_tag") = py::none(), py::arg("end_face_tag") = py::none(),
      py::arg("side_face_tag") = py::none(), py::arg("start_edge_tag") = py::none(),
      py::arg("end_edge_tag") = py::none(), py::arg("seam_edge_tag") = py::none(),
      "Create a cylinder with native kernel-backed Face and Edge topology tags.\n\n"
      "The cylinder extends ``height`` along ``axis`` from the bottom face.\n\n"
      "Args:\n"
      "    radius: Cylinder radius.\n"
      "    height: Cylinder length along ``axis``.\n"
      "    bottom_face_center: Geometric center of the cylinder's bottom\n"
      "        (start) face in the current coordinate system; the solid extends\n"
      "        the full ``height`` along ``axis`` from this point.\n"
      "    axis: Direction of the cylinder axis in the current coordinate\n"
      "        system.");
  m.def(
      "make_cone_rsolid",
      [axial_tags](const Length& bottom_radius, const Length& height, const Length& top_radius, const Point3& center,
                   const Direction3& axis, OptionalString tag_prefix, OptionalString result_tag,
                   OptionalString start_face, OptionalString end_face, OptionalString side_face,
                   OptionalString start_edge, OptionalString end_edge, OptionalString seam_edge) {
        return make_cone_rsolid(
            bottom_radius, height, top_radius, center, axis,
            axial_tags(std::move(tag_prefix), std::move(result_tag), std::move(start_face), std::move(end_face),
                       std::move(side_face), std::move(start_edge), std::move(end_edge), std::move(seam_edge)));
      },
      py::arg("bottom_radius"), py::arg("height"), py::arg("top_radius") = 0.0,
      py::arg("bottom_face_center") = origin(), py::arg("axis") = unit_z(), py::kw_only(),
      py::arg("tag_prefix") = py::none(), py::arg("result_tag") = py::none(), py::arg("start_face_tag") = py::none(),
      py::arg("end_face_tag") = py::none(), py::arg("side_face_tag") = py::none(),
      py::arg("start_edge_tag") = py::none(), py::arg("end_edge_tag") = py::none(),
      py::arg("seam_edge_tag") = py::none(),
      "Create a cone or frustum with native kernel-backed topology tags.\n\n"
      "The solid extends ``height`` along ``axis`` from the bottom face,\n"
      "tapering from ``bottom_radius`` to ``top_radius`` (a cone when\n"
      "``top_radius`` is 0).\n\n"
      "Args:\n"
      "    bottom_radius: Radius of the bottom (start) face.\n"
      "    height: Frustum length along ``axis``.\n"
      "    top_radius: Radius of the top face; 0 produces a cone.\n"
      "    bottom_face_center: Geometric center of the bottom (start) face in\n"
      "        the current coordinate system; the solid extends the full\n"
      "        ``height`` along ``axis`` from this point.\n"
      "    axis: Direction of the frustum axis in the current coordinate\n"
      "        system.");
  m.def(
      "make_sphere_rsolid",
      [](const Length& radius, const Point3& center) { return make_sphere_rsolid(radius, center); }, py::arg("radius"),
      py::arg("center") = origin(), "Create a sphere solid.");
}

// A point of a workplane: a vertex of the model or numbers.
struct PointOrVertexTag {
  static constexpr auto name = py::detail::const_name("Vertex | simplecadapi.types.Point3");
};
struct EdgeOrWireTag {
  static constexpr auto name = py::detail::const_name("Edge | Wire");
};
// The base of a placed workplane: a workplane value or a named plane (or a plane mapping), as sketches take.
struct WorkplaneOrPlaneNameTag {
  static constexpr auto name = py::detail::const_name("simplecadapi.types.Plane");
};

PointOrVertex point_or_vertex(const AnyOf<PointOrVertexTag>& point, const char* name) {
  if (py::isinstance<Vertex>(point.value))
    return point.value.cast<Vertex>();
  if (py::isinstance<Shape>(point.value))
    throw py::type_error(std::string(name) + " must be a Vertex or a point (x, y, z)");
  return Scalar3(point.value.cast<Point3>());
}

EdgeOrWire edge_or_wire(const AnyOf<EdgeOrWireTag>& curve) {
  if (py::isinstance<Edge>(curve.value))
    return curve.value.cast<Edge>();
  if (py::isinstance<Wire>(curve.value))
    return curve.value.cast<Wire>();
  throw py::type_error("curve must be an Edge or a Wire");
}

std::optional<Scalar3> optional_point(const std::optional<Point3>& point) {
  return point ? std::optional<Scalar3>(*point) : std::nullopt;
}
std::optional<Scalar3> optional_direction(const std::optional<Direction3>& direction) {
  return direction ? std::optional<Scalar3>(*direction) : std::nullopt;
}

void bind_workplanes(py::module_& m) {
  m.def(
      "make_workplane_rworkplane",
      [](const Point3& origin, const Direction3& normal, const Direction3& x_dir) {
        return make_workplane_rworkplane(origin, normal, x_dir);
      },
      py::arg("origin") = origin(), py::arg("normal") = unit_z(), py::arg("x_dir") = py::make_tuple(1, 0, 0),
      "Create a recorded workplane from an origin, a normal and an x direction in the current coordinate system.");
  m.def(
      "make_workplane_from_face_rworkplane",
      [](const Face& face, const std::optional<Point3>& origin, const std::optional<Edge>& x_edge,
         const std::optional<Direction3>& x_dir, const Length& offset, bool flip) {
        return make_workplane_from_face_rworkplane(face, optional_point(origin), x_edge, optional_direction(x_dir),
                                                   offset, flip);
      },
      py::arg("face"), py::kw_only(), py::arg("origin") = py::none(), py::arg("x_edge") = py::none(),
      py::arg("x_dir") = py::none(), py::arg("offset") = 0.0, py::arg("flip") = false,
      "Create a workplane on a planar face (its normal, its centre or a given origin, x along an edge).");
  m.def(
      "make_workplane_from_points_rworkplane",
      [](const AnyOf<PointOrVertexTag>& a, const AnyOf<PointOrVertexTag>& b, const AnyOf<PointOrVertexTag>& c) {
        return make_workplane_from_points_rworkplane(point_or_vertex(a, "a"), point_or_vertex(b, "b"),
                                                     point_or_vertex(c, "c"));
      },
      py::arg("a"), py::arg("b"), py::arg("c"), "Create a workplane through three points (origin a, x towards b).");
  m.def(
      "make_workplane_from_axis_rworkplane",
      [](const Edge& axis, const Angle& angle, const std::optional<Face>& face) {
        return make_workplane_from_axis_rworkplane(axis, angle, face);
      },
      py::arg("axis"), py::arg("angle") = 0.0, py::kw_only(), py::arg("face") = py::none(),
      "Create a workplane through a straight edge or a circle's axis, turned about it by an angle.");
  m.def("make_workplane_midplane_rworkplane", &make_workplane_midplane_rworkplane, py::arg("face_a"), py::arg("face_b"),
        "Create the workplane halfway between two parallel planar faces.");
  m.def(
      "make_workplane_normal_to_curve_rworkplane",
      [](const AnyOf<EdgeOrWireTag>& curve, const Scalar& at, const std::optional<Direction3>& x_dir) {
        return make_workplane_normal_to_curve_rworkplane(edge_or_wire(curve), at, optional_direction(x_dir));
      },
      py::arg("curve"), py::arg("at") = 0.0, py::kw_only(), py::arg("x_dir") = py::none(),
      "Create a workplane normal to a curve at a fraction of its length (a sweep profile's plane).");
  m.def(
      "make_workplane_offset_rworkplane",
      [](const AnyOf<WorkplaneOrPlaneNameTag>& base, const Vector3& offset, const Angle& rx, const Angle& ry,
         const Angle& rz) {
        if (py::isinstance<Workplane>(base.value))
          return make_workplane_offset_rworkplane(base.value.cast<const Workplane&>(), offset, rx, ry, rz);
        const Value given = scad::pybind::value_from_python(base.value);
        const PlaneFrame plane = sketch_plane_in_current_coordinates(given);
        const Workplane named = Workplane::from_frame(CoordinateSystem(plane.origin, plane.x_axis, plane.y_axis));
        return make_workplane_offset_rworkplane(named, offset, rx, ry, rz,
                                                given.is_string() ? std::optional(given.as_string()) : std::nullopt);
      },
      py::arg("base") = "XY", py::arg("offset") = std::make_tuple(0.0, 0.0, 0.0), py::arg("rx") = 0.0,
      py::arg("ry") = 0.0, py::arg("rz") = 0.0,
      "Create a workplane moved and turned relative to a workplane or a named plane (the editor's handles).");
}

void bind_brep_region(py::module_& m) {
  m.def(
      "load_brep_region_rsolid",
      [](const AnyOf<PathTag>& path, const std::string& sha256, const OptionalString& tag_prefix) {
        return load_brep_region_rsolid(path_text(path), sha256, tag_prefix);
      },
      py::arg("path"), py::arg("sha256"), py::kw_only(), py::arg("tag_prefix") = py::none(),
      "Load a hash-pinned, target-derived BREP region snapshot as one Solid.\n\n"
      "The complete artifact SHA-256 is verified before native BREP decoding. In a\n"
      "GraphSession, ``path`` must be relative and is replayed relative to the replay\n"
      "process working directory. Model JSON records the locator and digest, not the\n"
      "sidecar bytes.");
  m.def(
      "_brep_region_path",
      [](const AnyOf<PathTag>& path, bool for_graph) {
        return scad::io::checked_region_path(path_text(path), for_graph);
      },
      py::arg("path"), py::kw_only(), py::arg("for_graph"),
      "The checks on a .scadbrep locator (graph replay: relative, no drive, no '..', '/' separators).");
  m.def(
      "load_brep_region_rshell",
      [](const AnyOf<PathTag>& path, const std::string& sha256, const OptionalString& tag_prefix) {
        return load_brep_region_rshell(path_text(path), sha256, tag_prefix);
      },
      py::arg("path"), py::arg("sha256"), py::kw_only(), py::arg("tag_prefix") = py::none(),
      "Load a hash-pinned, target-derived BREP face region as one Shell.\n\n"
      "The Shell keeps target-derived topology and is tagged with imported-sidecar\n"
      "provenance. Use ordinary replayable surface operations to join it to fitted\n"
      "or analytic feature faces. GraphSession requires a relative sidecar path.");
}

// The names `simplecadapi/__init__.py` exports for these operators.
void bind_aliases(py::module_& m) {
  static constexpr std::pair<const char*, const char*> kAliases[] = {
      {"create_angle_arc", "make_angle_arc_redge"},
      {"create_angle_arc_wire", "make_angle_arc_rwire"},
      {"create_arc", "make_three_point_arc_redge"},
      {"create_arc_wire", "make_three_point_arc_rwire"},
      {"create_box", "make_box_rsolid"},
      {"create_circle_edge", "make_circle_redge"},
      {"create_circle_face", "make_circle_rface"},
      {"create_circle_wire", "make_circle_rwire"},
      {"create_cylinder", "make_cylinder_rsolid"},
      {"create_face_from_wire", "make_face_from_wire_rface"},
      {"create_face_from_wires", "make_face_from_wires_rface"},
      {"create_helix", "make_helix_redge"},
      {"create_helix_wire", "make_helix_rwire"},
      {"create_interpolated_spline", "make_interpolated_spline_redge"},
      {"create_interpolated_spline_wire", "make_interpolated_spline_rwire"},
      {"create_line", "make_line_redge"},
      {"create_periodic_spline_wire", "make_periodic_spline_rwire"},
      {"create_point", "make_point_rvertex"},
      {"create_polyline_wire", "make_polyline_rwire"},
      {"create_rectangle_face", "make_rectangle_rface"},
      {"create_rectangle_wire", "make_rectangle_rwire"},
      {"create_segment", "make_segment_redge"},
      {"create_segment_wire", "make_segment_rwire"},
      {"create_sphere", "make_sphere_rsolid"},
      {"create_spline", "make_spline_redge"},
      {"create_spline_wire", "make_spline_rwire"},
      {"create_wire_from_edges", "make_wire_from_edges_rwire"},
  };
  for (const auto& [alias, name] : kAliases)
    m.attr(alias) = m.attr(name);
}

// Measurements the parity tests compare with the reference SDK (which reads them off OCP).
void bind_testing(py::module_& m) {
  py::module_ t = m.def_submodule("_geometry_testing", "measurements for the geometry parity tests");
  t.def("bbox", [](const Shape& shape) {
    const auto b = shape.bounding_box();
    return std::array<double, 6>{b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax};
  });
  // `count` points along an edge, evenly in parameter, for checking the winding of a curve.
  t.def("sample", [](const Edge& edge, int count) {
    BRepAdaptor_Curve curve(TopoDS::Edge(edge.wrapped()));
    std::vector<std::array<double, 3>> points;
    for (int i = 0; i <= count; ++i) {
      const gp_Pnt p =
          curve.Value(curve.FirstParameter() + (curve.LastParameter() - curve.FirstParameter()) * i / count);
      points.push_back({p.X(), p.Y(), p.Z()});
    }
    return points;
  });
  // Distinct faces / edges / vertices of the shape (TopExp::MapShapes).
  t.def("counts", [](const Shape& shape) {
    const auto count = [&](TopAbs_ShapeEnum kind) {
      NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> map;
      TopExp::MapShapes(shape.wrapped(), kind, map);
      return map.Extent();
    };
    return py::dict("faces"_a = count(TopAbs_FACE), "edges"_a = count(TopAbs_EDGE),
                    "vertices"_a = count(TopAbs_VERTEX));
  });
}

}  // namespace

void bind_ops_geometry(py::module_& m) {
  bind_lines(m);
  bind_circles(m);
  bind_rectangles(m);
  bind_arcs(m);
  bind_splines(m);
  bind_helix(m);
  bind_wires_and_faces(m);
  bind_primitives(m);
  bind_brep_region(m);
  bind_workplanes(m);
  bind_aliases(m);
  bind_testing(m);
  scad::register_geometry_executors(scad::reactive::ExecutorRegistry::global());
}

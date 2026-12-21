#include "bindings.hpp"
#include "occt/occt.hpp"
#include "scad/core/error.hpp"
#include "scad/reactive/tag_view.hpp"

#ifdef _WIN32
#include <OSD_ThreadPool.hxx>
#endif

PYBIND11_MODULE(_native, m, py::mod_gil_not_used()) {
  m.doc() = "SimpleCADAPI on OpenCASCADE, implemented in C++ (pybind11).";
#ifdef _WIN32
  // Windows stops worker threads before unloading the extension. Join OCCT's
  // workers at interpreter shutdown while they can still service the wakeup.
  py::module_::import("atexit").attr("register")(py::cpp_function([] {
    const auto& pool = OSD_ThreadPool::DefaultPool(1);
    if (pool->HasThreads() && !pool->IsInUse()) {
      pool->Init(1);
      pool->SetNbDefaultThreadsToLaunch(1);
    }
  }));
#endif
  scad::set_error_module_name("simplecadapi._cpp");
  scad::pybind::register_exceptions(m);
  scad::reactive::install_tag_view();  // tags of recorded values are read through their recorded history

  bind_core(m);
  bind_topo(m);
  bind_reactive(m);  // before the operator areas: they accept Scalar expressions
  bind_semantic(m);
  bind_io(m);
  bind_ql(m);
  bind_render(m);
  bind_ops_geometry(m);
  bind_ops_features(m);
  bind_sketch(m);
  bind_surface(m);
  bind_surface_editing(m);  // after bind_surface: adds its names to the `surface` namespace
  bind_std(m);
  bind_product(m);
  bind_canonical(m);
  bind_sdk_compat(m);                // names the Python layers above import from the lower modules
  scad::pybind::occt::bind_occt(m);  // the OCCT classes the kept Python layers use (OCP's names)
}

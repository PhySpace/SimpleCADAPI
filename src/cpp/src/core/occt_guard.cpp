#include <Standard_Failure.hxx>

#include <exception>

#include "scad/core/error.hpp"

namespace scad {

void rethrow_occt_failure() {
  try {
    throw;
  } catch (const Standard_Failure& failure) {
    throw KernelError(failure.ExceptionType(), failure.what());
  } catch (const std::exception&) {
    throw;
  } catch (...) {
    throw KernelError("UnknownException", "a non-standard exception escaped OpenCASCADE");
  }
}

}  // namespace scad

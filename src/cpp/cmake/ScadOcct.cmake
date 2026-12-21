# Locate OpenCASCADE and expose it as one INTERFACE target, scad::occt.
#
# Developer and release builds use the same OCCT release. tools/build_occt.py
# supplies the static kernel and the SDK's modelling patches.

set(SCAD_OCCT_PREFIX "" CACHE PATH
  "Install prefix of an OpenCASCADE build (the one holding lib/cmake/opencascade)")

if(SCAD_OCCT_PREFIX)
  # An explicit prefix must win over a cached package or a user package
  # registry entry, including when the requested installation is invalid.
  set(OpenCASCADE_DIR "${SCAD_OCCT_PREFIX}/lib/cmake/opencascade")
  find_package(OpenCASCADE 8.0.2 EXACT CONFIG REQUIRED PATHS "${OpenCASCADE_DIR}" NO_DEFAULT_PATH)
else()
  find_package(OpenCASCADE 8.0.2 EXACT CONFIG REQUIRED)
endif()

message(STATUS "OpenCASCADE ${OpenCASCADE_VERSION} (${OpenCASCADE_DIR})")
foreach(_header BRepFilletAPI_YPatch.hxx BRepOffsetAPI_GraphPatch.hxx)
  if(NOT EXISTS "${OpenCASCADE_INCLUDE_DIR}/${_header}")
    message(FATAL_ERROR "Missing ${_header}. Build the SDK's patched OCCT with src/cpp/tools/build_occt.py.")
  endif()
endforeach()

# Only the toolkits scad uses.  Keeping this list explicit keeps static links
# small and makes a missing toolkit fail at configure time, not at link time.
set(SCAD_OCCT_TOOLKITS
  # Foundation classes
  TKernel TKMath
  # Modeling data
  TKG2d TKG3d TKGeomBase TKBRep
  # Modeling algorithms
  TKGeomAlgo TKTopAlgo TKPrim TKBO TKBool TKShHealing TKFillet TKOffset TKFeat TKMesh TKHLR
  # Data exchange: STEP / STL / BREP-adjacent readers and writers
  TKDE TKXSBase TKDESTEP TKDESTL
  # XCAF is what STEP assemblies read into.
  TKXCAF TKCAF TKLCAF TKCDF TKService TKRWMesh TKXmlXCAF TKBinXCAF TKBin TKBinL TKXml TKXmlL TKStd TKStdL TKVCAF TKV3d)

add_library(scad_occt INTERFACE)
add_library(scad::occt ALIAS scad_occt)

set(_scad_missing "")
foreach(_tk IN LISTS SCAD_OCCT_TOOLKITS)
  if(TARGET ${_tk})
    target_link_libraries(scad_occt INTERFACE ${_tk})
  else()
    list(APPEND _scad_missing ${_tk})
  endif()
endforeach()
if(_scad_missing)
  message(FATAL_ERROR "Required OCCT toolkits are missing: ${_scad_missing}")
endif()

# Every scad source includes OCCT headers by their flat name.
if(OpenCASCADE_INCLUDE_DIR)
  target_include_directories(scad_occt SYSTEM INTERFACE "${OpenCASCADE_INCLUDE_DIR}")
endif()

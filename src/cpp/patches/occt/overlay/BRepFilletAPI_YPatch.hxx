// SPDX-License-Identifier: LGPL-2.1-only WITH OCCT-exception-1.0
#ifndef _BRepFilletAPI_YPatch_HeaderFile
#define _BRepFilletAPI_YPatch_HeaderFile

#include <NCollection_DataMap.hxx>
#include <NCollection_DynamicArray.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <BRepTools_History.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Pnt.hxx>

//! Y transition between a concave and a convex constant-radius fillet whose edges meet,
//! tangentially or nearly so, at a vertex where their two non-shared support faces are
//! tangent or nearly tangent.
//!
//! Situation (the "Y junction"): edges Ein = T^A (concave) and Eout = T^B (convex) share the
//! face T and the vertex V; A and B meet at V along an unselected edge with a dihedral angle
//! close to 180 degrees.  Two rolling-ball bands cannot meet there: one ball centre lies
//! outside the material, the other inside, and both claim the same wedge of T.
//!
//! Strategy: both bands stop at the cross-sections whose contacts on T coincide (P*); the
//! wedge between V and P* is covered by two G1 ribbons, each tangent to its own support
//! and band, tangent to each other along a seam from V to P*.  Every other fillet,
//! including the far ends of these two bands, is computed by the standard algorithm.
class BRepFilletAPI_YPatch
{
public:
  //! One detected junction and, after Perform, its measured result.
  struct Junction
  {
    TopoDS_Vertex Vertex;
    TopoDS_Edge   Concave, Convex;          //!< Ein (T^A) and Eout (T^B)
    TopoDS_Face   Common, Concave2, Convex2; //!< T, A, B
    double RConcave = 0., RConvex = 0.;
    double SupportAngle = 0.;     //!< angle between the A and B normals at V (radians)
    gp_Pnt        Split;                 //!< P*, where both bands touch T
    bool Pinch     = false; //!< built as a pinch, not a Y
    double SeamAngle    = -1.;    //!< max normal angle across the ribbon seam (radians)
    double BandAngle    = -1.;    //!< max normal angle ribbon/band and ribbon/support
    double EndAngle[2]  = {-1., -1.}; //!< max normal angle at the band end: convex, concave
    double ContactAngle = -1.;    //!< max normal angle ribbon/support along the contacts
  };

  //! Largest A/B support angle (radians) still treated as a junction (near tangency).
  static constexpr double MaxSupportAngle() { return 0.35; } // ~20 degrees

  //! Finds every junction among the constant-radius fillet edges in theRadii.
  Standard_EXPORT static NCollection_DynamicArray<Junction> Detect(const TopoDS_Shape&               theShape,
                                                             const NCollection_DataMap<TopoDS_Shape, double, TopTools_ShapeMapHasher>& theRadii);

  //! Pinch instead of Y (thePinch): between V and P* both bands become rolling balls whose
  //! radius shrinks to zero at V and whose contacts on T coincide, so they touch T and each
  //! other along one curve (G1) and end together in V; no ribbon of their own.
  //! Builds the filleted solid: theRadii holds every requested edge (each constant radius).
  //! Returns false, leaving theResult untouched, when no junction exists or any step fails
  //! (construction, sewing, validity, self-interference, continuity gate).  theHistory maps
  //! input sub-shapes to the result (Modified / Generated / Removed).
  Standard_EXPORT static bool Perform(const TopoDS_Shape&               theShape,
                                                  const NCollection_DataMap<TopoDS_Shape, double, TopTools_ShapeMapHasher>& theRadii,
                                                  TopoDS_Shape&                      theResult,
                                                  occ::handle<BRepTools_History>&         theHistory,
                                                  NCollection_DynamicArray<Junction>&      theReport,
                                                  const bool             thePinch = false);
};

#endif

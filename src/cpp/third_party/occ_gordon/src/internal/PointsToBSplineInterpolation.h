/*
* SPDX-License-Identifier: Apache-2.0
* SPDX-FileCopyrightText: 2018 German Aerospace Center (DLR)
*
* Created: 2018-08-06 Martin Siggel <Martin.Siggel@dlr.de>
*/

#ifndef POINTSTOBSPLINEINTERPOLATION_H
#define POINTSTOBSPLINEINTERPOLATION_H

#include <NCollection_Array1.hxx>
#include <NCollection_HArray1.hxx>
#include <gp_Pnt.hxx>
#include <Geom_BSplineCurve.hxx>
#include <math_Matrix.hxx>
#include <vector>

namespace occ_gordon_internal
{

/**
 * @brief Implements the b-spline interpolation algorithm as described by
 * Park (2000): Choosing nodes and knots in closed B-spline curve interpolation to point data
 */
class PointsToBSplineInterpolation
{
public:
    explicit PointsToBSplineInterpolation(const occ::handle<NCollection_HArray1<gp_Pnt>> & points,
                                          unsigned int maxDegree = 3, bool continuousIfClosed = false);

    PointsToBSplineInterpolation(const occ::handle<NCollection_HArray1<gp_Pnt>> & points,
                                 const std::vector<double>& parameters, unsigned int maxDegree = 3,
                                 bool continuousIfClosed = false);

    /// Returns the interpolation curve
    occ::handle<Geom_BSplineCurve> Curve() const;

    operator occ::handle<Geom_BSplineCurve>() const;

    /// Returns the parameters of the interpolated points
    const std::vector<double>& Parameters() const;

    /// Returns the degree of the b-spline interpolation
    unsigned int Degree() const;

private:
    /// computes the maximum distance of the given points
    /// TODO: move to bsplinealgorithms::scale
    double maxDistanceOfBoundingBox(const NCollection_Array1<gp_Pnt>& points) const;

    bool isClosed() const;

    bool needsShifting() const;

    /// curve coordinates to be fitted by the B-spline
    const occ::handle<NCollection_HArray1<gp_Pnt>> m_pnts;

    std::vector<double> m_params;

    /// degree of the B-spline
    int m_degree;

    /// determines the continuous closing of curve
    bool m_C2Continuous;
};

} // namespace occ_gordon_internal

#endif // POINTSTOBSPLINEINTERPOLATION_H

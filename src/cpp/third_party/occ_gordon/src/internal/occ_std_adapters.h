/*
* SPDX-License-Identifier: Apache-2.0
* SPDX-FileCopyrightText: 2024 German Aerospace Center (DLR)
*/

#ifndef OCC_STD_ADAPTERS_H
#define OCC_STD_ADAPTERS_H


#include <NCollection_HArray1.hxx>
#include <gp_Pnt.hxx>
#include <vector>

inline occ::handle<NCollection_HArray1<double>> OccFArray(const std::vector<double>& vector)
{
    occ::handle<NCollection_HArray1<double>> array = new NCollection_HArray1<double>(1, static_cast<int>(vector.size()));
    int ipos = 1;
    for (const auto& value : vector) {
        array->SetValue(ipos, value);
        ipos++;
    }

    return array;
}


inline occ::handle<NCollection_HArray1<int>> OccIArray(const std::vector<int>& vector)
{
    occ::handle<NCollection_HArray1<int>> array = new NCollection_HArray1<int>(1, static_cast<int>(vector.size()));
    int ipos = 1;
    for (const auto& value : vector) {
        array->SetValue(ipos++, value);
    }

    return array;
}

/// Converters between std::vectors and opencascade vectors
inline occ::handle<NCollection_HArray1<gp_Pnt>> OccArray(const std::vector<gp_Pnt>& pnts)
{
    occ::handle<NCollection_HArray1<gp_Pnt>> result = new NCollection_HArray1<gp_Pnt>(1, static_cast<int>(pnts.size()));
    int idx = 1;
    for (std::vector<gp_Pnt>::const_iterator it = pnts.begin(); it != pnts.end(); ++it, ++idx) {
        result->SetValue(idx, *it);
    }
    return result;
}

#endif //  OCC_STD_ADAPTERS_H

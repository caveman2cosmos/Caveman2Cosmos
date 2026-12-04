#pragma once
#include <cstddef>
#include <functional>

// Reachable sets contain plots of one map. Hash coordinates with fixed 32-bit
// arithmetic, never a heap address or sizeof(CvPlot). This keeps VC7.1 and the
// x64 compatibility table's bucket traversal identical without an ordered tree.
template<class Plot> struct StablePlotHash
{
    enum { bucket_size = 4, min_buckets = 8 };
    std::size_t operator()(const Plot* plot) const
    {
        if (plot == NULL) return 0;
        const unsigned int x = static_cast<unsigned int>(plot->getX());
        const unsigned int y = static_cast<unsigned int>(plot->getY());
        return static_cast<std::size_t>((x * 2654435761u) ^ (y * 2246822519u) ^ 0xDEADBEEFu);
    }
    bool operator()(const Plot* left, const Plot* right) const
    {
        if (left == right) return false;
        if (left == NULL || right == NULL) return left == NULL;
        if (left->getY() != right->getY()) return left->getY() < right->getY();
        if (left->getX() != right->getX()) return left->getX() < right->getX();
        // Preserve pointer identity for distinct objects sharing coordinates;
        // such plots cannot occur together in a reachable set of a single map.
        return std::less<const Plot*>()(left, right);
    }
};

#pragma once

#include <cstddef>
#include <vector>

namespace UnitArtStyleCache
{

// Append missing entries in the same unit/mesh order as the XML merge. The
// temporary index avoids repeatedly searching both art define vectors.
template <class Tag>
void copyMissingTags(std::vector<Tag>& target, const std::vector<Tag>& source,
	const std::vector<int>& meshOffsets)
{
	std::vector<const Tag*> missing(meshOffsets.back(), static_cast<const Tag*>(NULL));
	const int numUnits = meshOffsets.size() - 1;
	for (size_t i = 0; i < source.size(); ++i)
	{
		const Tag& tag = source[i];
		if (tag.iUnitType >= 0 && tag.iUnitType < numUnits && tag.iMeshIndex >= 0
			&& tag.iMeshIndex < meshOffsets[tag.iUnitType + 1] - meshOffsets[tag.iUnitType])
		{
			const int index = meshOffsets[tag.iUnitType] + tag.iMeshIndex;
			// Getters use the first matching entry, including an empty string.
			if (missing[index] == NULL)
			{
				missing[index] = &tag;
			}
		}
	}
	for (size_t i = 0; i < target.size(); ++i)
	{
		const Tag& tag = target[i];
		if (tag.iUnitType >= 0 && tag.iUnitType < numUnits && tag.iMeshIndex >= 0
			&& tag.iMeshIndex < meshOffsets[tag.iUnitType + 1] - meshOffsets[tag.iUnitType])
		{
			missing[meshOffsets[tag.iUnitType] + tag.iMeshIndex] = NULL;
		}
	}
	for (size_t i = 0; i < missing.size(); ++i)
	{
		if (missing[i] != NULL)
		{
			target.push_back(*missing[i]);
		}
	}
}

}

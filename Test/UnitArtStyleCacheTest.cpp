#include "UnitArtStyleCache.h"
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <string>

struct Tag
{
	int iUnitType, iMeshIndex;
	std::string szTag;
	bool operator==(const Tag& other) const
	{
		return iUnitType == other.iUnitType && iMeshIndex == other.iMeshIndex && szTag == other.szTag;
	}
};

static unsigned int state = 17;
static unsigned int next()
{
	state = state * 1664525u + 1013904223u;
	return state;
}

static const Tag* find(const std::vector<Tag>& tags, int unit, int mesh)
{
	for (size_t i = 0; i < tags.size(); ++i)
		if (tags[i].iUnitType == unit && tags[i].iMeshIndex == mesh) return &tags[i];
	return NULL;
}

// The previous getters/setters use the first matching entry and append in
// unit/mesh order. Keep this deliberately slow reference independent of the index.
static void reference(std::vector<Tag>& target, const std::vector<Tag>& source, const std::vector<int>& offsets)
{
	for (int unit = 0; unit + 1 < (int)offsets.size(); ++unit)
		for (int mesh = 0; mesh < offsets[unit + 1] - offsets[unit]; ++mesh)
			if (find(target, unit, mesh) == NULL)
			{
				const Tag* tag = find(source, unit, mesh);
				if (tag != NULL) target.push_back(*tag);
			}
}

static std::vector<Tag> tags(int units)
{
	std::vector<Tag> result;
	const int count = next() % 90;
	for (int i = 0; i < count; ++i)
	{
		Tag tag;
		tag.iUnitType = (int)(next() % (units + 3)) - 1;
		tag.iMeshIndex = (int)(next() % 6) - 1;
		// Empty strings still override inherited values; duplicate keys are allowed.
		tag.szTag = next() % 3 ? std::string(1, (char)('A' + next() % 26)) : "";
		result.push_back(tag);
	}
	return result;
}

int main()
{
	for (int trial = 0; trial < 10000; ++trial)
	{
		const int units = next() % 20;
		std::vector<int> offsets(1, 0);
		for (int i = 0; i < units; ++i) offsets.push_back(offsets.back() + next() % 5);
		std::vector<Tag> actual = tags(units), expected = actual;
		for (int module = 0; module < 5; ++module)
		{
			const std::vector<Tag> source = tags(units), before = source;
			reference(expected, source, offsets);
			UnitArtStyleCache::copyMissingTags(actual, source, offsets);
			assert(actual == expected);
			assert(source == before);
		}
		const std::vector<Tag> before = actual;
		UnitArtStyleCache::copyMissingTags(actual, actual, offsets);
		assert(actual == before);
	}
	std::puts("PASS: 50000 ordered art merges, duplicates, empty values, invalid keys, empty meshes, and self-copy");
}

# Early Well building line

Two prehistoric buildings complete the progression before the existing Town
Well. Both use the existing XML fresh-water and automatic-replacement mechanics;
no DLL or Python changes are required.

| Building | Technology | Base construction cost | Materials | Direct health | Gold per turn | Flammability | Automatic successor |
|---|---|---|---|---|---|---|---|
| Water Pit | Tool Making | 20 | None | -1 | 0 | 0 | Well at Carpentry |
| Well | Carpentry | 80 | Wood or Prime Timber | 0 | -1 | -2 | Town Well at Masonry |

Both provide fresh water without requiring prior fresh-water or river access.
The standard fresh-water health benefit is shared between water sources and
does not stack. With the current +1 fresh-water health setting, Water Pit adds
net zero health to a previously dry city; Well adds +1. In a city that already
has fresh water, their direct health effects remain -1 and 0 respectively.
Normal construction-cost scaling still applies.

`ObsoleteTech`, `ObsoletesToBuilding` and replacement lists provide automatic
upgrades and prevent obsolete lower tiers from being rebuilt. Existing Town
Well and later buildings are unchanged. Workshop requirements are unchanged.

English and Polish names and Civilopedia entries are provided. The Water Pit
button is imported from routeRev as `UnpackedArt/art/interface/buttons/buildings/water_pit.dds`.
Well has a separate wooden-well button at
`UnpackedArt/art/interface/buttons/buildings/wooden_well.dds`.
Both buttons are opaque 64x64 classic DXT1 DDS files. The generated wooden-well
source and prompt are retained in `DevExtras/ArtCandidates/`.
The standard FPK packaging pipeline exposes these source files at the runtime
`Art/Interface/Buttons/Buildings/` paths referenced by the art XML.

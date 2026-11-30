#pragma once

#ifndef CvPlotPaging_h__
#define CvPlotPaging_h__

class CvMap;
class CvPlot;
class CvViewport;

struct CvPlotPaging
{
	enum TerrainPriority { TERRAIN_BACKGROUND, TERRAIN_AHEAD, TERRAIN_SCREEN };
	struct TerrainBounds
	{
		int left, right, bottom, top;
		bool contains(int dx, int dy) const { return dx >= left && dx <= right && dy >= bottom && dy <= top; }
	};
	struct TerrainView
	{
		TerrainView() : x(0), y(0), screenSamples(0), valid(false), screen(), ahead() {}
		TerrainPriority priority(const CvMap& map, int x, int y) const;
		int x, y;
		int screenSamples;
		bool valid;
		TerrainBounds screen, ahead;
	};

	static TerrainView measureTerrainView(const CvMap& map, const CvViewport& viewport, const CvPlot& camera,
		int leadX, int leadY, int aheadTiles, int aheadTilesY = -1);

	typedef int paging_handle;
	static const int INVALID_HANDLE;

	static void ResetPaging();
	static void UpdatePaging();
	static bool landmarksOnly();
static bool deferPageIns();
	static unsigned int filterGraphics(const class CvPlot& plot, unsigned int layers);

	static paging_handle AddPlot(class CvPlot* plot);
	static void RemovePlot(paging_handle handle);
};

#endif // CvPlotPaging_h__

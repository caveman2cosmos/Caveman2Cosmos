"""Native regression for the adaptive graphics pager's spatial and pressure rules."""

from NativeFixtureTest import compile_and_run


SOURCE = r'''
#include "GraphicsPagingWindow.h"
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <set>
#include <utility>

using namespace GraphicsPagingWindow;

int main()
{
    PlotRing scan;
    int dx = 0, dy = 0;
    for (int radius = 0; radius <= 24; ++radius)
    {
        scan.reset();
        std::set<std::pair<int, int> > visited;
        int previous = 0;
        while (scan.next(radius, dx, dy))
        {
            const int distance = std::max(std::abs(dx), std::abs(dy));
            assert(previous <= distance && distance <= radius);
            assert(visited.insert(std::make_pair(dx, dy)).second);
            previous = distance;
        }
        assert(visited.size() == (2 * radius + 1) * (2 * radius + 1));
        assert(!scan.next(radius, dx, dy));
    }
    scan.reset();
    assert(scan.next(0, dx, dy) && dx == 0 && dy == 0);
    assert(!scan.next(0, dx, dy));
    assert(scan.next(1, dx, dy) && dx == -1 && dy == -1);

    for (int length = 1; length <= 64; ++length)
    {
        for (int offset = -2 * length; offset <= 2 * length; ++offset)
        {
            const int wrapped = mapCoordinate(offset, length, true);
            assert(wrapped >= 0 && wrapped < length && (offset - wrapped) % length == 0);
            assert(mapCoordinate(offset, length, false) ==
                (offset >= 0 && offset < length ? offset : -1));
        }
        for (int from = 0; from < length; ++from)
        {
            for (int to = 0; to < length; ++to)
            {
                const int direct = std::abs(from - to);
                assert(axisDistance(from, to, length, false) == direct);
                assert(axisDistance(from, to, length, true) == std::min(direct, length - direct));
            }
        }
    }
    assert(withinDistance(3, 4, 6));
    assert(!withinDistance(3, 4, 5));
    assert(!withinDistance(0, 0, 0));
    assert(withinDistance(40000, 40000, 60000));

    assert(signedOffset(123, 0, 124, true) == 1);
    assert(signedOffset(0, 123, 124, true) == -1);
    assert(signedOffset(0, 123, 124, false) == 123);
    assert(signedOffset(0, 62, 124, true) == -62);

    const ViewArea empty;
    const ViewArea first(7, 7, 2, 2);
    const ViewArea next(8, 7, 2, 2);
    std::deque<Tile> queue;
    updateViewQueue(queue, empty, empty, first, empty, 32, 32, false, false);
    assert(queue.size() == 25);
    assert(queue.front().x == 7 && queue.front().y == 7);
    queue.pop_front();
    updateViewQueue(queue, first, empty, next, empty, 32, 32, false, false);
    assert(queue.size() == 24);
    std::set<std::pair<int, int> > moved;
    for (std::deque<Tile>::const_iterator i = queue.begin(); i != queue.end(); ++i)
    {
        assert(next.contains(*i, 32, 32, false, false));
        assert(moved.insert(std::make_pair(i->x, i->y)).second);
    }
    assert(moved.count(std::make_pair(7, 7)) == 0);
    assert(moved.count(std::make_pair(10, 7)) == 1);

    const ViewArea ahead = next.ahead(1, 0);
    queue.clear();
    updateViewQueue(queue, empty, empty, ahead, next, 32, 32, false, false);
    assert(queue.size() == 20);
    for (std::deque<Tile>::const_iterator i = queue.begin(); i != queue.end(); ++i)
    {
        assert(i->x > 10 && i->x <= 14);
    }
    const ViewArea reverse(7, 7, 2, 2);
    updateViewQueue(queue, ahead, next, reverse.ahead(-1, 0), reverse, 32, 32, false, false);
    assert(queue.size() == 20);
    for (std::deque<Tile>::const_iterator i = queue.begin(); i != queue.end(); ++i)
    {
        assert(i->x >= 1 && i->x < 5);
    }

    const ViewArea edge(0, 0, 20, 20);
    queue.clear();
    updateViewQueue(queue, empty, empty, edge, empty, 6, 4, true, false);
    assert(queue.size() == 24);
    std::set<std::pair<int, int> > wrappedTiles;
    for (std::deque<Tile>::const_iterator i = queue.begin(); i != queue.end(); ++i)
    {
        assert(i->x >= 0 && i->x < 6 && i->y >= 0 && i->y < 4);
        assert(wrappedTiles.insert(std::make_pair(i->x, i->y)).second);
    }

    const Mode expected[8] = { NORMAL, LANDMARKS_ONLY, NORMAL, LANDMARKS_ONLY,
        NORMAL, LANDMARKS_ONLY, PAUSE_PAGE_INS, LANDMARKS_ONLY };
    for (int mask = 0; mask < 8; ++mask)
        assert(modeForTurn((mask & 1) != 0, (mask & 2) != 0, (mask & 4) != 0) == expected[mask]);

    assert(keepRecentGraphics(false, 2499, 1000));
    assert(!keepRecentGraphics(false, 2500, 1000));
    assert(!keepRecentGraphics(true, 1001, 1000));
    assert(keepRecentGraphics(false, 50, 0xfffffff0u));

    const unsigned int all = 63, city = 32, fort = 2, roads = 8;
    assert(allowedLayers(all, 0, false, true) == all);
    assert(allowedLayers(all, city | fort, true, true) == (city | fort));
    assert(allowedLayers(roads, city | fort, true, true) == 0);
    assert(allowedLayers(all, 0, true, true) == 0);
    assert(allowedLayers(all, city | fort, false, false) == 0);
    assert(allowedLayers(all, city | fort, true, false) == 0);

    const unsigned long long mib = 1024ULL * 1024;
    const unsigned long long limit = 2048 * mib;
    assert(!underPressure(false, limit, limit, false, 0, 0));
    assert(underPressure(false, limit + 1, limit, false, 0, 0));
    assert(underPressure(true, 2000 * mib, limit, false, 0, 0));
    assert(!underPressure(true, 1919 * mib, limit, false, 0, 0));
    assert(!underPressure(false, 1024 * mib, limit, true, 512 * mib, 384 * mib));
    assert(underPressure(false, 1024 * mib, limit, true, 512 * mib - 1, 384 * mib));
    assert(underPressure(false, 1024 * mib, limit, true, 800 * mib, 384 * mib - 1));
    assert(underPressure(true, 1024 * mib, limit, true, 767 * mib, 512 * mib));
    assert(!underPressure(true, 1024 * mib, limit, true, 768 * mib, 512 * mib));
    assert(!underPressure(false, 5000 * mib, 6000 * mib, false, 0, 0));
    puts("PASS: paging queues, map edges, fog, AI layers and memory pressure.");
}
'''


if __name__ == "__main__":
    compile_and_run(SOURCE, "GraphicsPagingWindowRegression")

#pragma once
#include <vector>

class CvPlot;
class CvSelectionGroup;
class FAStar;

// A native preview can start at the visible suffix of a world-space route.
// The suffix retains the movement/turn values calculated from the real unit.
namespace OffscreenInterfacePath
{
 struct Node
 {
  const CvPlot* plot;
  int turns, moves;
  Node(const CvPlot* p, int t, int m) : plot(p), turns(t), moves(m) {}
 };
 typedef std::vector<Node> Route;
 struct Context
 {
  const FAStar* finder;
  const CvSelectionGroup* group;
  const Route& route;
  Context(const FAStar* f, const CvSelectionGroup* g, const Route& r) : finder(f), group(g), route(r) {}
  const Node* find(const CvPlot* plot) const
  {
   for (unsigned int i=0; i<route.size(); ++i) if (route[i].plot==plot) return &route[i];
   return NULL;
  }
  bool edge(const CvPlot* from, const CvPlot* to) const
  {
   for (unsigned int i=1; i<route.size(); ++i)
    if (route[i-1].plot==from && route[i].plot==to) return true;
   return false;
  }
 };
 inline const Context*& current() { static const Context* context=NULL; return context; }
 inline const Context* active(const FAStar* finder, const void* group)
 {
  const Context* c=current();
  return c && c->finder==finder && c->group==group ? c : NULL;
 }
 class Scope
 {
  const Context* previous;
  Scope(const Scope&);
  Scope& operator=(const Scope&);
 public:
  explicit Scope(const Context& c) : previous(current()) { current()=&c; }
  ~Scope() { current()=previous; }
 };
 template<class Resident>
 unsigned int visibleSuffix(const Route& route, Resident resident)
 {
  unsigned int first=static_cast<unsigned int>(route.size());
  while (first && resident(route[first-1].plot)) --first;
  return first;
 }
}

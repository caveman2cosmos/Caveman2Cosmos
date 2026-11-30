#pragma once

//  $Header:
//------------------------------------------------------------------------------------------------
//
//  FILE:    CvPropertySolver.h
//
//  PURPOSE: Singleton class for solving the system of property manipulators
//
//------------------------------------------------------------------------------------------------
#ifndef CV_PROPERTY_SOLVER_H
#define CV_PROPERTY_SOLVER_H

#include "CvProperties.h"
#include "CvPropertySource.h"
#include "CvPropertyInteraction.h"
#include "CvPropertyPropagator.h"
#include <deque>

class CvGameObject;
class CvPropertyManipulators;

typedef std::map<const CvGameObject*, CvProperties> PropertySolverMapType;

class PropertySolverMap
{
public:
	int getPredictValue(const CvGameObject* pObject, PropertyTypes eProperty);
	void addChange(const CvGameObject* pObject, PropertyTypes eProperty, int iChange);

	void computePredictValues();
	void applyChanges();

protected:
	PropertySolverMapType m_mapProperties;
	PropertySolverMapType m_mapPropertyChanges;
};

class CvPropertySolver;

class PropertySourceContext
{
public:
	PropertySourceContext(CvPropertySource* pSource, const CvGameObject* pObject);
	CvPropertySource* getSource() const;
	const CvGameObject* getObject() const;
	int getData1() const;
	int getData2() const;
	void setData1(int iData);
	void setData2(int iData);

	void doPredict(CvPropertySolver* pSolver);
	void doCorrect(CvPropertySolver* pSolver);

protected:
	CvPropertySource* m_pSource;
	const CvGameObject* m_pObject;
	int m_iCurrentAmount;
	int m_iData1;
	int m_iData2;
};

class PropertyInteractionContext
{
public:
	PropertyInteractionContext(CvPropertyInteraction* pInteraction, const CvGameObject* pObject);
	CvPropertyInteraction* getInteraction() const;
	const CvGameObject* getObject() const;

	void doPredict(CvPropertySolver* pSolver);
	void doCorrect(CvPropertySolver* pSolver);

protected:
	CvPropertyInteraction* m_pInteraction;
	const CvGameObject* m_pObject;
	int m_iCurrentAmountSource;
	int m_iCurrentAmountTarget;
};

// Keep the original turn snapshot in small blocks. The x86 standard library
// copies vector elements on growth, including any allocations they own.
template <class T>
class PropertyPropagationStorage
{
public:
	PropertyPropagationStorage() : m_size(0) {}

	void append(const T& entry)
	{
		if (m_size % PAGE_SIZE == 0)
		{
			m_pages.push_back(Page());
		}
		m_pages.back().entries[m_size % PAGE_SIZE] = entry;
		++m_size;
	}

	const T& operator[](size_t index) const
	{
		return m_pages[index / PAGE_SIZE].entries[index % PAGE_SIZE];
	}

	size_t size() const { return m_size; }
	void clear() { m_pages.clear(); m_size = 0; }

private:
	enum { PAGE_SIZE = 128 };
	struct Page { T entries[PAGE_SIZE]; };
	std::deque<Page> m_pages;
	size_t m_size;
};

struct PropertyPropagatorTarget
{
	const CvGameObject* object;
	int amount;
};

typedef PropertyPropagationStorage<PropertyPropagatorTarget> PropertyPropagatorTargets;

struct PropertyPropagatorContext
{
	CvPropertyPropagator* propagator;
	size_t firstTarget;
	size_t targetCount;

	void doPredict(CvPropertySolver* pSolver, const PropertyPropagatorTargets& targets, std::vector<int>& amounts) const;
	void doCorrect(CvPropertySolver* pSolver, const PropertyPropagatorTargets& targets, std::vector<int>& amounts) const;
};

class CvPropertySolver
{
public:
	void doTurn();

	void instantiateSource(const CvGameObject* pObject, CvPropertySource* pSource);
	void instantiateInteraction(const CvGameObject* pObject, CvPropertyInteraction* pInteraction);
	void instantiatePropagator(const CvGameObject* pObject, CvPropertyPropagator* pPropagator);
	void instantiateManipulators(const CvGameObject* pObject, const CvPropertyManipulators* pMani);
	void instantiateGlobalManipulators(const CvGameObject* pObject);
	void gatherActiveManipulators();

	void predictSources();
	void correctSources();

	void predictInteractions();
	void correctInteractions();

	void predictPropagators();
	void correctPropagators();

	std::vector<int>& getCache1();
	std::vector<int>& getCache2();

	// Passed on to the solver map
	void addChange(const CvGameObject* pObject, PropertyTypes eProperty, int iChange);
	int getPredictValue(const CvGameObject* pObject, PropertyTypes eProperty);

protected:
	void gatherGlobalManipulators();
	void resetPropertyChanges();
	void gatherAndSolve();

	std::vector<PropertySourceContext> m_aSourceContexts;
	std::vector<PropertyInteractionContext> m_aInteractionContexts;
	PropertyPropagationStorage<PropertyPropagatorContext> m_aPropagatorContexts;
	PropertyPropagatorTargets m_aPropagatorTargets;
	std::vector<const CvGameObject*> m_apPropagatorTargetScratch;
	std::vector<int> m_aiPropagatorAmountScratch;
	std::vector<int> m_aiCache1;
	std::vector<int> m_aiCache2;

	std::vector<const CvPropertyManipulators*> m_apGlobalManipulators;
	PropertySolverMap m_mapProperties;
};

#endif

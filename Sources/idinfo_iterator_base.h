#pragma once

#ifndef idinfo_iterator_h__
#define idinfo_iterator_h__

#include "FProfiler.h"
#include "FAssert.h"

//#include "LinkedList.h"

struct IDInfo;

template < class Facade, class Value >
class idinfo_iterator_core_access
{
public:
	static Value* resolve(const Facade& facade, const IDInfo& info) { return facade.resolve(info); }
};

// Base class for iteration using indexed iteration functions (CvPlayer::firstCity/nextCity etc.)
template < class Derived, class Value >
class idinfo_iterator_base : public bst::iterator_facade<Derived, Value*, bst::forward_traversal_tag, Value*>
{
public:
	typedef idinfo_iterator_base<Derived, Value> base_type;

	idinfo_iterator_base() : m_list(nullptr), m_node(nullptr), m_ptr(nullptr) {}
	explicit idinfo_iterator_base(const CLinkList<IDInfo>* list) : m_list(list), m_node(list->head())
	{
		// We start by incrementing
		increment();
	}

private:
	typedef idinfo_iterator_core_access<Derived, Value> core_access;
	friend class bst::iterator_core_access;

	void increment()
	{
		PROFILE_EXTRA_FUNC();
		if (m_node == nullptr)
		{
			m_ptr = nullptr;
		}
		else
		{
			// Safety net: on rare occasions the underlying CLinkList<IDInfo> has been observed
			// corrupted into a cycle of stale (already-deleted) entries - same failure mode
			// copy_iterator.h guards against on the copying side. Without a cap, a run of dead
			// nodes closing into a cycle spins here forever (m_node never reaches nullptr,
			// m_ptr never resolves), hanging the whole game. No legitimate list has anywhere
			// near this many consecutive dead entries, so hitting the cap means corruption,
			// not a false positive; better to end iteration early than hang indefinitely.
			static const int MAX_DEAD_NODE_SAFETY_CAP = 100000;
			int iDeadNodesSkipped = 0;
			do
			{
				m_ptr = core_access::resolve(derived(), m_node->m_data);
				// Immediately increment to the next node so any changes relating to m_ptr can't invalidate the iterator
				m_node = m_list->next(m_node);

				if (m_ptr == nullptr && ++iDeadNodesSkipped >= MAX_DEAD_NODE_SAFETY_CAP)
				{
					FErrorMsg("idinfo_iterator_base::increment: safety cap hit skipping dead entries - likely a corrupted/cyclic underlying list, stopping iteration early");
					m_node = nullptr;
					break;
				}
			} while (m_ptr == nullptr && m_node != nullptr);
		}
	}

	bool equal(idinfo_iterator_base const& other) const
	{
		return this->m_ptr == other.m_ptr;
	}

	Value* dereference() const { return m_ptr; }

	Derived& derived()
	{
		return *static_cast<Derived*>(this);
	}

	Derived const& derived() const
	{
		return *static_cast<Derived const*>(this);
	}

	const CLinkList<IDInfo>* m_list;
	CLLNode<IDInfo>* m_node;
	Value* m_ptr;
};

#define DECLARE_IDINFO_ITERATOR(item_type, itr_name) \
	class itr_name : public idinfo_iterator_base<itr_name, item_type> \
	{ \
	public: \
		itr_name() {} \
		explicit itr_name(const CLinkList<IDInfo>* list) : base_type(list) {} \
	private: \
		friend class idinfo_iterator_core_access<itr_name, item_type>; \
		item_type* resolve(const IDInfo& info) const; \
	};

#endif // idinfo_iterator_h__

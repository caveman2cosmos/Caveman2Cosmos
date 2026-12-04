#pragma once

#include "CvStructs.h"

// Existing raw records keep their size and field offsets in the save format.
// Write zeroes for the unused bytes after the last field.
namespace LegacySaveRecord
{
	template<class T>
	struct FieldBytes
	{
		enum { size = sizeof(T) };
	};

	template<>
	struct FieldBytes<OrderData>
	{
		enum { size = offsetof(OrderData, bSave) + sizeof(bool) };
	};

	template<>
	struct FieldBytes<TradeData>
	{
		enum { size = offsetof(TradeData, m_bHidden) + sizeof(bool) };
	};

	template<class T>
	const uint8_t* data(const T& record, uint8_t* bytes)
	{
		if (FieldBytes<T>::size == sizeof(T))
			return reinterpret_cast<const uint8_t*>(&record);

		memcpy(bytes, &record, FieldBytes<T>::size);
		memset(bytes + FieldBytes<T>::size, 0, sizeof(T) - FieldBytes<T>::size);
		return bytes;
	}
}

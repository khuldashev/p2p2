import { useEffect, useState } from 'react'
import { api } from '../api'

export function OrdersPage({ token }) {
  const [orders, setOrders] = useState([])
  useEffect(() => {
    api(token).get('orders/')
      .then(res => setOrders(res.data.results))
      .catch(console.error)
  }, [token])

  return (
    <ul className="space-y-2">
      {orders.map(o => (
        <li key={o.id} className="p-3 border rounded">
          {o.order_type.toUpperCase()} {o.amount_cf}CF @ {o.price_ton}TON
        </li>
      ))}
    </ul>
  )
}
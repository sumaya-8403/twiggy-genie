import { useEffect, useState } from 'react'
import { api } from './api'
import FoodPhoto from './FoodPhoto'
import { ORDER_STEPS } from './steps'

export const when = (seconds) => new Date(seconds * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

// The last 20 orders, newest first.
export default function OrderHistory({ onReport }) {
  const [orders, setOrders] = useState(null)
  const [problem, setProblem] = useState('')

  useEffect(() => { api('/orders').then(setOrders, (error) => setProblem(error.message)) }, [])

  if (problem) return <p className="problem" role="alert">{problem}</p>
  if (!orders) return <p className="quiet">Loading…</p>
  if (orders.length === 0) return <p className="quiet">No orders yet. Ask Genie for something tasty.</p>

  return (
    <ul className="history">
      {orders.map((order) => (
        <li key={order.order_id} className="card">
          <h2>{order.restaurant_name}</h2>
          <p>{when(order.placed_at)} · {order.order_id}</p>
          <ul>
            {order.items.map((item) => (
              <li key={item.dish_id} className="history-item">
                <FoodPhoto dish={item.name} />
                <span>{item.quantity} × {item.name}</span>
                <span>₹{item.line_total}</span>
              </li>
            ))}
          </ul>
          <p><b>₹{order.total}</b> · {ORDER_STEPS[order.status] || 'Cancelled'}{order.stars && ` · You gave ${order.stars} ★`}</p>
          <button className="link" onClick={() => onReport(order.order_id)}>Report a concern</button>
        </li>
      ))}
    </ul>
  )
}

import { useState } from 'react'
import { api } from './api'
import FoodPhoto from './FoodPhoto'

export default function Cart({ cart, open, busy, onChange, onCheckOut, onClose }) {
  const [problem, setProblem] = useState('')

  async function setQuantity(dishId, quantity) {
    try {
      onChange(await api(`/cart/items/${dishId}`, 'PUT', { quantity }))
      setProblem('')
    } catch (error) {
      setProblem(error.message)
    }
  }

  return (
    <aside className={open ? 'bag open' : 'bag'} aria-label="Your bag">
      <button className="link bag-close" onClick={onClose}>Close</button>
      <h2>Your bag</h2>
      {cart.restaurant_name && <p className="quiet">From {cart.restaurant_name}</p>}

      <ul className="lines">
        {cart.items.map((item) => (
          <li key={item.dish_id}>
            <FoodPhoto dish={item.name} />
            <span>{item.name}</span>
            <span className="price">₹{item.line_total}</span>
            <span className="quantity">
              <button aria-label={`One less ${item.name}`} disabled={busy}
                      onClick={() => setQuantity(item.dish_id, item.quantity - 1)}>−</button>
              {item.quantity}
              <button aria-label={`One more ${item.name}`} disabled={busy}
                      onClick={() => setQuantity(item.dish_id, item.quantity + 1)}>+</button>
            </span>
          </li>
        ))}
      </ul>
      {problem && <p className="problem" role="alert">{problem}</p>}

      {cart.items.length === 0
        ? <p className="quiet">Ask Genie for something and it will appear here.</p>
        : (
          <div className="bag-foot">
            <p className="total"><span>Total</span><span>₹{cart.total}</span></p>
            <p className="quiet">About {cart.eta_minutes} minutes</p>
            <button className="btn btn-cream" disabled={busy} onClick={onCheckOut}>Check out</button>
          </div>
        )}
    </aside>
  )
}

import { useEffect, useRef, useState } from 'react'
import { api, stream } from './api'

const STEPS = { PLACED: 'Placed', ACCEPTED: 'Accepted', PREPARING: 'Preparing', OUT_FOR_DELIVERY: 'On the way', DELIVERED: 'Delivered' }

// Follows an order live. Once it is delivered, asks for a review.
export default function OrderCard({ orderId }) {
  const [order, setOrder] = useState(null)
  const [supportEmail, setSupportEmail] = useState('')
  const [problem, setProblem] = useState('')
  const card = useRef(null)

  useEffect(() => {
    const stop = new AbortController()
    stream(`/orders/${orderId}/live`, 'GET', undefined, (event) => {
      setOrder(event.order)
      setSupportEmail(event.support_email)
    }, stop.signal).catch((error) => { if (!stop.signal.aborted) setProblem(error.message) })
    return () => stop.abort() // stop listening when the card leaves the page
  }, [orderId])

  const loaded = Boolean(order)
  useEffect(() => { card.current?.scrollIntoView({ block: 'nearest' }) }, [loaded]) // it arrives after the reply

  async function review(event) {
    event.preventDefault()
    const form = new FormData(event.target)
    try {
      setOrder(await api(`/orders/${orderId}/review`, 'POST', { stars: Number(form.get('stars')), comment: form.get('comment') }))
      setProblem('')
    } catch (error) {
      setProblem(error.message)
    }
  }

  if (!order) return problem ? <p className="problem" role="alert">{problem}</p> : null
  const now = Object.keys(STEPS).indexOf(order.status)

  return (
    <div className="ticket order" ref={card}>
      <h3>{order.status === 'CANCELLED' ? 'Order cancelled' : STEPS[order.status]}</h3>
      <p>{order.order_id} from {order.restaurant_name}</p>
      {now >= 0 && (
        <ol className="track" aria-hidden="true">
          {Object.values(STEPS).map((label, index) => <li key={label} className={index <= now ? 'reached' : ''}>{label}</li>)}
        </ol>
      )}

      {order.status === 'DELIVERED' && !order.stars && (
        <form className="review" onSubmit={review}>
          <fieldset>
            <legend>How was it?</legend>
            {[1, 2, 3, 4, 5].map((stars) => (
              <label key={stars} className="tick"><input type="radio" name="stars" value={stars} required />{stars} ★</label>
            ))}
          </fieldset>
          <label>Anything to add?<textarea name="comment" maxLength={500} rows="2" /></label>
          <button className="btn">Send review</button>
        </form>
      )}
      {order.stars && <p>You gave this order {order.stars} ★. {order.stars > 2 ? 'Thank you!' : 'Sorry it wasn’t good.'}</p>}
      {problem && <p className="problem" role="alert">{problem}</p>}
      {supportEmail && (
        <p>Something wrong? <a href={`mailto:${supportEmail}?subject=${encodeURIComponent(`Problem with order ${order.order_id}`)}`}>Email {supportEmail}</a></p>
      )}
    </div>
  )
}

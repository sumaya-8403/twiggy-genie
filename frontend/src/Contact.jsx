import { emailLink } from './email'

// How to complain about an order. The dataset has no restaurant phone numbers or emails.
export default function Contact({ text, order_id, restaurant_name, support_email, onReport }) {
  const email = { restaurant_name, order_id, topic: 'Help with my order', message: '' }
  return (
    <div className="ticket contact">
      <h3>{restaurant_name}</h3>
      <p>{text}</p>
      <button className="btn" onClick={() => onReport(order_id)}>Report a problem</button>
      {support_email && <a className="link" href={emailLink(support_email, email)}>Email about {restaurant_name}</a>}
    </div>
  )
}

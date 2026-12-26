// Opens the user's own email app with everything filled in. Twiggy doesn't send emails itself.
export function emailLink(address, { restaurant_name, order_id, topic, message }) {
  const subject = `${restaurant_name}: ${topic} (order ${order_id})`
  const body = `Dear ${restaurant_name} team,\n\n${message}\n\nOrder: ${order_id}\nConcern: ${topic}`
  return `mailto:${address}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
}

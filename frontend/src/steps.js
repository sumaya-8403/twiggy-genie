// Turns Genie's tool calls into words a person can read.

export const ORDER_STEPS = { PLACED: 'Placed', ACCEPTED: 'Accepted', PREPARING: 'Preparing', OUT_FOR_DELIVERY: 'On the way', DELIVERED: 'Delivered' }

const LABELS = {
  search_restaurants: ['Searching restaurants', 'Searched restaurants'],
  get_menu: ['Reading the menu', 'Read the menu'],
  add_to_cart: ['Adding to your bag', 'Added to your bag'],
  update_cart_item: ['Updating your bag', 'Updated your bag'],
  view_cart: ['Checking your bag', 'Checked your bag'],
  preview_order: ['Checking the order', 'Checked the order'],
  place_order: ['Placing the order', 'Asked Twiggy to place the order'],
  track_order: ['Tracking the order', 'Tracked the order'],
  cancel_order: ['Cancelling the order', 'Asked Twiggy to cancel'],
  update_profile: ['Updating your profile', 'Updated your profile'],
}

const FILTERS = {
  query: (v) => `“${v}”`,
  cuisine: (v) => v,
  veg_only: (v) => v && 'veg only',
  max_price: (v) => `under ₹${v}`,
  min_rating: (v) => `rated ${v}+`,
  max_eta_minutes: (v) => `within ${v} min`,
  min_spice: (v) => `spice ${v}+`,
  max_spice: (v) => `spice up to ${v}`,
  exclude_allergens: (v) => v.length > 0 && `no ${v.join(', ')}`,
}

export function describeStep({ name, args, done, failed }) {
  const [doing, did] = LABELS[name] || [name, name]
  const filters = Object.entries(args).map(([key, value]) => value != null && FILTERS[key]?.(value))
  const label = !done ? `${doing}…` : failed ? doing : did
  return [label, ...filters.filter(Boolean)].join(' · ')
}

export function describeResult({ name, result }) {
  if (result.error) {
    // "Error executing tool add_to_cart: DIET_BLOCKED: Fish Fry does not fit…" → the last part,
    // without the advice meant for AI assistants.
    const words = result.error.replace(/^.*?[A-Z_]{4,}: /, '').replace(/ (Call preview_order|Ask the user).*/, '')
    return { done: true, failed: true, outcome: words }
  }
  if (name === 'search_restaurants') {
    const count = result.restaurants.length
    return { done: true, outcome: count ? `${count} found` : 'nothing fits' }
  }
  if (result.total != null && result.items) return { done: true, outcome: `₹${result.total}` }
  return { done: true }
}

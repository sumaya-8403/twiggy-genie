// "Mysore Masala Dosa (Large)" -> /food/mysore-masala-dosa.jpg
const photoOf = (dish) => `/food/${dish.split(' (')[0].toLowerCase().replace(/[^a-z]+/g, '-')}.jpg`

// A dish without a photo simply shows none.
export default function FoodPhoto({ dish }) {
  return (
    <img className="food" src={photoOf(dish)} alt={dish} width="64" height="64"
         onError={(event) => { event.target.hidden = true }} />
  )
}

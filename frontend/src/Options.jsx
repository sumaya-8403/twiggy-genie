import FoodPhoto from './FoodPhoto'

// Up to 3 dishes to choose from. Names, prices and times come from Twiggy, not from Gemini.
// The dish id is sent too, as a restaurant can sell two dishes with the same name.
// Earlier lists can still be chosen from: the server checks every dish again when it is added.
export default function Options({ dishes, question, isLatest, busy, send }) {
  return (
    <div className="options">
      <ul>
        {dishes.map((dish) => (
          <li key={dish.id} className="option">
            <FoodPhoto dish={dish.name} />
            <h3>{dish.name}</h3>
            <p>{dish.restaurant_name}</p>
            <p><b>₹{dish.price}</b> · {dish.eta_minutes} min · {dish.rating} ★</p>
            <button className="btn" disabled={busy} aria-label={`Choose ${dish.name} from ${dish.restaurant_name}`}
                    onClick={() => send(`I'll take the ${dish.name} from ${dish.restaurant_name}`, dish.id)}>Choose</button>
          </li>
        ))}
      </ul>
      <p>{question}</p>
      {isLatest && <button className="link" disabled={busy} onClick={() => send('More options')}>More options</button>}
    </div>
  )
}

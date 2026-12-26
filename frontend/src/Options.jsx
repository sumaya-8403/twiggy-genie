import FoodPhoto from './FoodPhoto'

// Up to 3 dishes to choose from. Names, prices and times come from Twiggy, not from Gemini.
export default function Options({ dishes, question, canChoose, send }) {
  return (
    <div className="options">
      <ul>
        {dishes.map((dish) => (
          <li key={dish.id} className="option">
            <FoodPhoto dish={dish.name} />
            <h3>{dish.name}</h3>
            <p>{dish.restaurant_name}</p>
            <p><b>₹{dish.price}</b> · {dish.eta_minutes} min · {dish.rating} ★</p>
            {canChoose && (
              <button className="btn" onClick={() => send(`I'll take the ${dish.name} from ${dish.restaurant_name}`)}
                      aria-label={`Choose ${dish.name} from ${dish.restaurant_name}`}>Choose</button>
            )}
          </li>
        ))}
      </ul>
      <p>{question}</p>
      {canChoose && <button className="link" onClick={() => send('More options')}>More options</button>}
    </div>
  )
}

// The profile part of a form. Sign-up uses it now, and the profile page will use it too.

const DIETS = { nonveg: 'I eat everything', eggetarian: 'Eggetarian', veg: 'Vegetarian', jain: 'Jain' }
const ALLERGENS = ['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']
const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']

export default function ProfileFields({ profile = {} }) {
  return (
    <>
      <label>Name<input name="name" required maxLength={80} defaultValue={profile.name} autoComplete="name" /></label>
      <label>Delivery address
        <input name="address" required minLength={3} maxLength={300} defaultValue={profile.address} autoComplete="street-address" />
      </label>
      <div className="pair">
        <label>City
          <select name="city" defaultValue={profile.city}>{CITIES.map((city) => <option key={city}>{city}</option>)}</select>
        </label>
        <label>Diet
          <select name="diet" defaultValue={profile.diet}>
            {Object.entries(DIETS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      </div>
      <fieldset>
        <legend>Allergies</legend>
        {ALLERGENS.map((name) => (
          <label key={name} className="tick">
            <input type="checkbox" name="allergens" value={name} defaultChecked={profile.allergens?.includes(name)} />
            {name.replace('_', ' ')}
          </label>
        ))}
      </fieldset>
      <label>Usual budget per order, in ₹ (optional)
        <input name="budget" type="number" min={1} defaultValue={profile.budget ?? ''} />
      </label>
    </>
  )
}

export function readProfile(form) {
  return {
    name: form.get('name'),
    address: form.get('address'),
    city: form.get('city'),
    diet: form.get('diet'),
    allergens: form.getAll('allergens'),
    budget: Number(form.get('budget')) || null,
  }
}

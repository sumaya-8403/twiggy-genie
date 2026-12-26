import { useState } from 'react'
import { api, setToken } from './api'
import FoodBackdrop from './FoodBackdrop'
import ProfileFields, { readProfile } from './ProfileFields'

const GUEST = { diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 500 }

export default function Login({ onLogin }) {
  const [signingUp, setSigningUp] = useState(false)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)

  async function enter(path, body) {
    setBusy(true)
    try {
      setToken((await api(path, 'POST', body)).token)
      onLogin()
    } catch (error) {
      setProblem(error.message)
      setBusy(false)
    }
  }

  function submit(event) {
    event.preventDefault()
    const form = new FormData(event.target)
    const account = { email: form.get('email'), password: form.get('password') }
    if (signingUp) enter('/auth/signup', { ...account, ...readProfile(form) })
    else enter('/auth/login', account)
  }

  return (
    <div className="login">
      <section className="hero">
        <FoodBackdrop />
        <span className="brand">Twiggy Genie</span>
        <h1>Say what you're craving. Genie does the rest.</h1>
        <p>It knows your diet, your allergies and your budget, and never orders without your yes.</p>
        <a className="credits" href="/photo-credits.html">Photo credits</a>
      </section>

      <form className="card" onSubmit={submit}>
        <h2>{signingUp ? 'Create your account' : 'Welcome back'}</h2>
        <label>Email<input name="email" type="email" required autoComplete="email" /></label>
        <label>Password
          <input name="password" type="password" required minLength={signingUp ? 8 : 1}
                 autoComplete={signingUp ? 'new-password' : 'current-password'} />
        </label>
        {signingUp && <ProfileFields />}
        {problem && <p className="problem" role="alert">{problem}</p>}
        <button className="btn" disabled={busy}>{signingUp ? 'Sign up' : 'Log in'}</button>
        <button type="button" className="link" onClick={() => { setSigningUp(!signingUp); setProblem('') }}>
          {signingUp ? 'I already have an account' : 'Create an account'}
        </button>
        <button type="button" className="link" disabled={busy} onClick={() => enter('/eval/token', GUEST)}>
          Try it as a guest (vegetarian, no peanuts, ₹500)
        </button>
      </form>
    </div>
  )
}

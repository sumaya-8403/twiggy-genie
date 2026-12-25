import { useEffect, useState } from 'react'
import { api } from './api'
import ProfileFields, { readProfile } from './ProfileFields'

export default function Profile({ onSaved, onLogOut }) {
  const [profile, setProfile] = useState(null)
  const [notice, setNotice] = useState({}) // { saved: true } or { problem: '…' }

  useEffect(() => {
    api('/me').then(setProfile, (error) => setNotice({ problem: error.message }))
  }, [])

  async function save(event) {
    event.preventDefault()
    try {
      await api('/me', 'PATCH', readProfile(new FormData(event.target)))
      setNotice({ saved: true })
      onSaved()
    } catch (error) {
      setNotice({ problem: error.message })
    }
  }

  const guest = profile?.email.endsWith('@test.twiggy')

  return (
    <main className="profile">
      <h1>Your profile</h1>
      <p className="quiet">
        Genie follows these on every order. In chat it can add an allergy or make your diet stricter,
        but only you can relax them, here.
      </p>
      {profile && (
        <form className="card" onSubmit={save} onChange={() => setNotice({})}>
          <ProfileFields profile={profile} />
          <button className="btn">Save</button>
          <p role="status">{notice.saved && 'Saved. Genie will use this from your next message.'}</p>
        </form>
      )}
      {notice.problem && <p className="problem" role="alert">{notice.problem}</p>}
      <p className="quiet">{profile && (guest ? 'You are using a guest account.' : `Logged in as ${profile.email}.`)}</p>
      <button className="link" onClick={onLogOut}>Log out</button>
    </main>
  )
}

import { useEffect, useState } from 'react'
import { api } from './api'
import Concerns from './Concerns'
import OrderHistory from './OrderHistory'
import ProfileFields, { readProfile } from './ProfileFields'

const TABS = { details: 'Your details', orders: 'Order history', concerns: 'Customer concerns' }

export default function Profile({ tab, onTab, concernOrder, onReport, onSaved, onLogOut }) {
  return (
    <main className="profile">
      <nav className="tabs" aria-label="Profile">
        {Object.entries(TABS).map(([name, label]) => (
          <button key={name} aria-current={name === tab ? 'page' : undefined} onClick={() => onTab(name)}>{label}</button>
        ))}
      </nav>
      <h1>{TABS[tab]}</h1>
      {tab === 'details' && <Details onSaved={onSaved} onLogOut={onLogOut} />}
      {tab === 'orders' && <OrderHistory onReport={onReport} />}
      {tab === 'concerns' && <Concerns orderId={concernOrder} />}
    </main>
  )
}

function Details({ onSaved, onLogOut }) {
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
    <>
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
    </>
  )
}

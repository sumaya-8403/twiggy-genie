import { useEffect, useState } from 'react'
import { api, clearToken, getToken } from './api'
import Cart from './Cart'
import Chat from './Chat'
import Login from './Login'
import { useChat } from './useChat'

export default function App() {
  const [loggedIn, setLoggedIn] = useState(Boolean(getToken()))

  function logOut() {
    clearToken()
    sessionStorage.removeItem('chat')
    setLoggedIn(false)
  }

  return loggedIn ? <Home onLogOut={logOut} /> : <Login onLogin={() => setLoggedIn(true)} />
}

function Home({ onLogOut }) {
  const [cart, setCart] = useState({ items: [], total: 0 })
  const [bagOpen, setBagOpen] = useState(false) // only matters on small screens

  async function refreshCart() {
    try {
      setCart(await api('/cart'))
    } catch (error) {
      if (error.status === 401) onLogOut() // the login has expired
    }
  }

  const chat = useChat(refreshCart)
  useEffect(() => { refreshCart() }, [])

  const count = cart.items.reduce((sum, item) => sum + item.quantity, 0)

  function checkOut() {
    setBagOpen(false)
    chat.send('Check out my cart')
  }

  return (
    <div className="home">
      <header className="top-bar">
        <span className="brand">Twiggy Genie</span>
        <nav>
          <button className="link" onClick={chat.startAgain} disabled={chat.busy}>New chat</button>
          <button className="link" onClick={onLogOut}>Log out</button>
          <button className="btn btn-cream bag-button" aria-expanded={bagOpen} onClick={() => setBagOpen(!bagOpen)}>
            Bag ({count})
          </button>
        </nav>
      </header>
      <Chat {...chat} />
      <Cart cart={cart} open={bagOpen} busy={chat.busy} onChange={setCart} onCheckOut={checkOut}
            onClose={() => setBagOpen(false)} />
    </div>
  )
}

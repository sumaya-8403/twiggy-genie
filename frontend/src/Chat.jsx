import { useEffect, useRef, useState } from 'react'
import FoodBackdrop from './FoodBackdrop'
import FoodPhoto from './FoodPhoto'
import Options from './Options'
import OrderCard from './OrderCard'
import { describeStep } from './steps'

const IDEAS = [
  'Something spicy under ₹300, in 30 minutes',
  'A masala dosa',
  'A dessert under ₹150',
]

export default function Chat({ messages, busy, send }) {
  const [text, setText] = useState('')
  const end = useRef(null)

  useEffect(() => { end.current.scrollIntoView({ block: 'end' }) }, [messages, busy]) // the yes button appears when busy ends

  function submit(event) {
    event.preventDefault()
    if (!text.trim() || busy) return
    send(text.trim())
    setText('')
  }

  return (
    <main className="chat">
      {messages.length === 0 && <FoodBackdrop />}
      <div className="messages" aria-live="polite">
        {messages.length === 0 && (
          <div className="welcome">
            <h1>What are you craving?</h1>
            <div className="ideas">
              {IDEAS.map((idea) => <button key={idea} className="idea" onClick={() => send(idea)}>{idea}</button>)}
            </div>
          </div>
        )}
        {messages.map((message, index) => {
          const last = index === messages.length - 1
          return message.role === 'user'
            ? <p key={index} className="mine">{message.text}</p>
            : <Reply key={index} {...message} working={last && busy} canAnswer={last && !busy} send={send} />
        })}
        <div ref={end} />
      </div>

      <form className="composer" onSubmit={submit}>
        <label className="visually-hidden" htmlFor="message">Message Genie</label>
        <input id="message" value={text} onChange={(e) => setText(e.target.value)} maxLength={1000}
               placeholder="Something spicy, under ₹300…" autoComplete="off" />
        <button className="btn" disabled={busy || !text.trim()}>Send</button>
      </form>
    </main>
  )
}

function Reply({ text, steps, error, options, orderId, question, dishes = [], working, canAnswer, send }) {
  return (
    <div className="reply">
      {steps.length > 0 && (
        <ul className="steps">
          {steps.map((step, index) => (
            <li key={index} className={step.failed ? 'failed' : step.done ? 'done' : ''}>
              {describeStep(step)}{step.outcome && <b> · {step.outcome}</b>}
            </li>
          ))}
        </ul>
      )}
      {text && <p className="words">{withBold(text)}</p>}
      {working && !text && <p className="thinking">Genie is thinking…</p>}
      {error && <p className="problem" role="alert">{error}</p>}
      {options && <Options {...options} canChoose={canAnswer} send={send} />}
      {orderId && <OrderCard orderId={orderId} />}
      {question && (
        <div className="ticket">
          <div className="photos">{dishes.map((dish) => <FoodPhoto key={dish} dish={dish} />)}</div>
          <p className="words">{withBold(question)}</p>
          {canAnswer && <button className="btn" onClick={() => send('yes')}>Yes, place order</button>}
        </div>
      )}
    </div>
  )
}

// Genie writes **bold**. React escapes everything else, so a reply can never add HTML to the page.
function withBold(text) {
  return text.trim().split('**').map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part))
}

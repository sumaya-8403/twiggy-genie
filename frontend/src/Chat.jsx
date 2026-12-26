import { useEffect, useRef, useState } from 'react'
import Contact from './Contact'
import FoodBackdrop from './FoodBackdrop'
import FoodPhoto from './FoodPhoto'
import Options from './Options'
import OrderCard from './OrderCard'
import { describeStep } from './steps'
import { canListen, speakReply, stopSpeaking, useVoice } from './useVoice'

const IDEAS = [
  'Something spicy under ₹300, in 30 minutes',
  'A masala dosa',
  'A dessert under ₹150',
]

export default function Chat({ messages, busy, send, onReport }) {
  const [text, setText] = useState('')
  const end = useRef(null)

  useEffect(() => { end.current.scrollIntoView({ block: 'end' }) }, [messages, busy]) // the yes button appears when busy ends

  // Speak to Genie and it speaks back. Type and it stays quiet.
  const askedAloud = useRef(false)
  const voice = useVoice({
    onHearing: setText,
    onHeard: (words) => { askedAloud.current = true; setText(''); send(words) },
  })
  useEffect(() => {
    if (busy || !askedAloud.current) return
    askedAloud.current = false
    speakReply(messages.at(-1))
  }, [busy])

  function submit(event) {
    event.preventDefault()
    if (!text.trim() || busy) return
    stopSpeaking()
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
            : <Reply key={index} {...message} isLatest={last} busy={busy} send={send} onReport={onReport} />
        })}
        <div ref={end} />
      </div>

      <form className="composer" onSubmit={submit}>
        <label className="visually-hidden" htmlFor="message">Message Genie</label>
        <input id="message" value={text} onChange={(e) => setText(e.target.value)} maxLength={1000}
               placeholder={voice.listening ? 'Listening…' : 'Something spicy, under ₹300…'} autoComplete="off" />
        {canListen && (
          <button type="button" className={voice.listening ? 'btn mic on' : 'btn mic'} disabled={busy} onClick={voice.listen}
                  aria-label={voice.listening ? 'Stop listening' : 'Speak your order'}>
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true">
              <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
          </button>
        )}
        <button className="btn" disabled={busy || voice.listening || !text.trim()}>Send</button>
        {voice.problem && <p className="problem" role="alert">{voice.problem}</p>}
      </form>
    </main>
  )
}

function Reply({ text, steps, error, options, contact, orderId, question, dishes = [], isLatest, busy, send, onReport }) {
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
      {isLatest && busy && !text && <p className="thinking">Genie is thinking…</p>}
      {error && <p className="problem" role="alert">{error}</p>}
      {options && <Options {...options} isLatest={isLatest} busy={busy} send={send} />}
      {contact && <Contact {...contact} onReport={onReport} />}
      {orderId && <OrderCard orderId={orderId} onReport={onReport} />}
      {question && (
        <div className="ticket">
          <div className="photos">{dishes.map((dish) => <FoodPhoto key={dish} dish={dish} />)}</div>
          <p className="words">{withBold(question)}</p>
          {isLatest && !busy && <button className="btn" onClick={() => send('yes')}>Yes, place order</button>}
        </div>
      )}
    </div>
  )
}

// Genie writes **bold**. React escapes everything else, so a reply can never add HTML to the page.
function withBold(text) {
  return text.trim().split('**').map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part))
}

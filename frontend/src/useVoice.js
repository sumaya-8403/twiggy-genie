import { useEffect, useRef, useState } from 'react'

// The browser's own speech tools, so there is no extra service or key. Firefox can't listen yet.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
export const canListen = Boolean(Recognition)
const LANGUAGE = 'en-IN'

const PROBLEMS = {
  'not-allowed': 'Please allow the microphone in your browser, then try again.',
  'no-speech': 'I didn’t hear anything. Please try again.',
}

// onHearing gets the words so far, onHeard gets them once the user stops talking.
export function useVoice({ onHearing, onHeard }) {
  const [listening, setListening] = useState(false)
  const [problem, setProblem] = useState('')
  const mic = useRef(null)
  const latest = useRef(null)
  latest.current = onHeard // the page may have changed while the user was talking

  useEffect(() => () => { mic.current?.abort(); stopSpeaking() }, []) // when the chat closes

  function listen() {
    if (listening) return mic.current.stop() // a second tap means "I'm done"
    stopSpeaking() // or the microphone would hear Genie
    speechSynthesis.speak(new SpeechSynthesisUtterance('')) // iPhones only let a page talk after a tap
    setProblem('')

    let words = ''
    mic.current = new Recognition()
    mic.current.lang = LANGUAGE
    mic.current.interimResults = true
    mic.current.onresult = (event) => {
      words = [...event.results].map((result) => result[0].transcript).join('')
      onHearing(words)
    }
    mic.current.onerror = (event) => {
      words = '' // never send half a sentence
      onHearing('')
      if (event.error !== 'aborted') setProblem(PROBLEMS[event.error] || 'Voice isn’t working right now. Please type instead.')
    }
    mic.current.onend = () => {
      setListening(false)
      if (words.trim()) latest.current(words.trim())
    }
    mic.current.start()
    setListening(true)
  }

  return { listening, problem, listen }
}

export const stopSpeaking = () => window.speechSynthesis?.cancel()

export function speakReply({ text, error, options, question }) {
  const dishes = options?.dishes.map((dish, index) =>
    `${index + 1}. ${dish.name} from ${dish.restaurant_name}, ₹${dish.price}, ${dish.eta_minutes} minutes.`) || []
  const words = [error, text, ...dishes, options?.question, question].filter(Boolean).join('\n')
    .replace(/₹(\d+)/g, '$1 rupees')
    .replace(/\*\*|⚠️|×|\(?ORD-\w+\)?/g, '') // things that sound odd out loud

  for (const line of words.split('\n').filter((line) => line.trim())) { // Chrome stops halfway through long speeches
    const speech = new SpeechSynthesisUtterance(line)
    speech.lang = LANGUAGE
    speechSynthesis.speak(speech)
  }
}

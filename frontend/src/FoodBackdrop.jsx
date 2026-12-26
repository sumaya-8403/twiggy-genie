import { useEffect, useState } from 'react'

// All vegetarian, because everyone sees these whatever their diet.
const SLIDES = ['pani-puri', 'mysore-masala-dosa', 'bhel-puri', 'dabeli', 'rasmalai']

// See-through food photos that fade into each other every 5 seconds.
export default function FoodBackdrop() {
  const [shown, setShown] = useState(0)

  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const timer = setInterval(() => setShown((now) => (now + 1) % SLIDES.length), 5000)
    return () => clearInterval(timer)
  }, [])

  return (
    <div className="backdrop" aria-hidden="true">
      {SLIDES.map((name, index) => (
        <img key={name} src={`/food/wide/${name}.jpg`} alt="" className={index === shown ? 'shown' : ''} />
      ))}
    </div>
  )
}

// Значки соцсетей: в lucide-react нет логотипов брендов, поэтому свои SVG
export function TelegramIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M21.94 4.3a1.2 1.2 0 0 0-1.62-1.33L2.9 9.66c-1.2.47-1.18 1.15-.21 1.45l4.47 1.4 1.72 5.3c.21.58.1.81.71.81.47 0 .68-.21.94-.47l2.26-2.2 4.7 3.47c.86.48 1.49.23 1.7-.8l3.05-14.32ZM8.36 12.33l9.43-5.95c.47-.28.9-.13.55.18l-7.73 6.97-.3 3.21-1.95-4.41Z" />
    </svg>
  )
}

export function InstagramIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="5" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="17.5" cy="6.5" r="0.6" fill="currentColor" />
    </svg>
  )
}

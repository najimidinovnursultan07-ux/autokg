// Аналитика посещений: Google Analytics 4 и/или Яндекс.Метрика.
// Счётчик включается, только если задан его номер при сборке:
//   VITE_GA_ID=G-XXXXXXXXXX   VITE_YM_ID=12345678
// Без номеров ничего не загружается и не отправляется (например, при локальной разработке).
// Кабинеты салонов и админка не считаются — это не покупатели.
// Личные данные (имена, телефоны, email) в аналитику не передаём.

const GA_ID = (import.meta.env.VITE_GA_ID || '').trim()
const YM_ID = Number(import.meta.env.VITE_YM_ID) || 0
const INTERNAL = /^\/(admin|dashboard|login|password-reset)(\/|$)/

let started = false

function loadScript(src) {
  const script = document.createElement('script')
  script.async = true
  script.src = src
  document.head.appendChild(script)
}

export function initAnalytics() {
  if (started || typeof window === 'undefined') return
  started = true
  if (GA_ID) {
    window.dataLayer = window.dataLayer || []
    window.gtag = function gtag() { window.dataLayer.push(arguments) }
    window.gtag('js', new Date())
    // Просмотры страниц отправляем сами при смене адреса (сайт — SPA)
    window.gtag('config', GA_ID, { send_page_view: false })
    loadScript(`https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(GA_ID)}`)
  }
  if (YM_ID) {
    window.ym = window.ym || function ym() { (window.ym.a = window.ym.a || []).push(arguments) }
    window.ym.l = Date.now()
    window.ym(YM_ID, 'init', { defer: true, clickmap: true, trackLinks: true, accurateTrackBounce: true, webvisor: true })
    loadScript('https://mc.yandex.ru/metrika/tag.js')
  }
  // Любая ссылка на WhatsApp (кнопки салонов, наш номер, футер) — отдельная цель
  document.addEventListener('click', (event) => {
    const link = event.target.closest?.('a[href*="wa.me/"]')
    if (link) trackEvent('whatsapp_click', { page: window.location.pathname })
  }, true)
}

export function isInternalPage(path) {
  return INTERNAL.test(path)
}

let lastPath = ''

export function trackPage(path) {
  if (!started || isInternalPage(path) || path === lastPath) return
  const referrer = lastPath ? window.location.origin + lastPath : document.referrer
  lastPath = path
  const url = window.location.href
  // Заголовок страницы ставится чуть позже (usePageMeta) — ждём его
  window.setTimeout(() => {
    if (GA_ID) window.gtag?.('event', 'page_view', { page_location: url, page_path: path, page_title: document.title })
    if (YM_ID) window.ym?.(YM_ID, 'hit', url, { title: document.title, referer: referrer })
  }, 300)
}

export function trackEvent(name, params = {}) {
  if (!started || isInternalPage(window.location.pathname)) return
  if (GA_ID) window.gtag?.('event', name, params)
  if (YM_ID) window.ym?.(YM_ID, 'reachGoal', name, params)
}

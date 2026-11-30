import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { initAnalytics, trackPage } from '../../utils/analytics.js'

// Считает каждый переход между страницами (фильтры каталога в адресе — тоже переход)
export default function AnalyticsTracker() {
  const { pathname, search } = useLocation()

  useEffect(() => { initAnalytics() }, [])
  useEffect(() => { trackPage(pathname + search) }, [pathname, search])

  return null
}

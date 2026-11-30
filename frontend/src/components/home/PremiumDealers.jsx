import { useMemo, useState } from 'react'
import { BadgeCheck, Crown } from 'lucide-react'
import { resolveMediaUrl } from '../../api/client.js'
import { initials, tileColor } from '../../utils/dealerTile.js'
import CarCard from '../cars/CarCard.jsx'
import Shelf from './Shelf.jsx'

const ALL = '__all__'

// Машины салонов по очереди: A1, B1, C1, A2, B2… — каждый салон попадает в начало ленты
function interleave(lists) {
  const result = []
  const longest = Math.max(0, ...lists.map((list) => list.length))
  for (let i = 0; i < longest; i += 1) {
    lists.forEach((list) => { if (list[i]) result.push(list[i]) })
  }
  return result
}

function DealerLogo({ dealer }) {
  return (
    <span className="shelf-dealer-logo" style={dealer.logo_url ? undefined : { background: tileColor(dealer.name) }}>
      {dealer.logo_url ? <img src={resolveMediaUrl(dealer.logo_url)} alt="" /> : <b>{initials(dealer.name)}</b>}
    </span>
  )
}

/**
 * Премиум-салоны: вкладки салонов и одна общая лента машин.
 * Блок всегда высотой в одну ленту, сколько бы премиум-салонов ни было.
 * dealers приходят уже в случайном порядке (перемешиваются при каждом заходе).
 */
export default function PremiumDealers({ dealers, carsBySlug }) {
  const [tab, setTab] = useState(ALL)
  const allCars = useMemo(() => interleave(dealers.map((d) => carsBySlug[d.slug] || [])), [dealers, carsBySlug])
  const active = dealers.find((d) => d.slug === tab)
  const cars = active ? carsBySlug[active.slug] || [] : allCars

  return (
    <section className="premium-block" aria-labelledby="premium-title">
      <div className="container premium-block-head">
        <span className="eyebrow"><Crown size={14} /> Премиум-салоны</span>
        <h2 id="premium-title">Проверенные салоны AutoBuy</h2>
      </div>
      {dealers.length > 1 && (
        <div className="premium-tabs" role="tablist" aria-label="Премиум-салоны">
          <button type="button" role="tab" aria-selected={!active} className={`premium-tab ${!active ? 'premium-tab--active' : ''}`} onClick={() => setTab(ALL)}>
            Все
          </button>
          {dealers.map((d) => (
            <button key={d.slug} type="button" role="tab" aria-selected={tab === d.slug} className={`premium-tab ${tab === d.slug ? 'premium-tab--active' : ''}`} onClick={() => setTab(d.slug)}>
              <DealerLogo dealer={d} /> {d.name}
            </button>
          ))}
        </div>
      )}
      <Shelf
        key={tab}
        title={active || dealers.length === 1 ? (() => {
          const d = active || dealers[0]
          return (
            <>
              {d.name}
              <BadgeCheck size={17} className="verified-mark" aria-label="Проверенный дилер" />
              <small className="premium-shelf-meta">{d.car_count} авто{d.city_name ? ` · ${d.city_name}` : ''}{d.reviews_count ? ` · ★ ${Number(d.rating).toFixed(1)}` : ''}</small>
            </>
          )
        })() : 'Машины премиум-салонов'}
        icon={active || dealers.length === 1 ? <DealerLogo dealer={active || dealers[0]} /> : null}
        allTo={active || dealers.length === 1 ? `/dealers/${(active || dealers[0]).slug}` : '/dealers'}
        allLabel={active || dealers.length === 1 ? 'Все авто салона' : 'Все салоны'}
      >
        {cars.map((car) => <div key={car.id} className="shelf-card"><CarCard car={car} /></div>)}
      </Shelf>
    </section>
  )
}

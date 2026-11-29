import { formatPrice } from '../../utils/format.js'
import { PRICE_RATING } from '../../utils/vehicles.js'

// Оценка цены по похожим объявлениям: значок в карточке или блок на странице машины
export default function PriceRating({ rating, detailed = false }) {
  const info = rating && PRICE_RATING[rating.rating]
  if (!info) return null
  if (!detailed) {
    return (
      <span className={`price-rating price-rating--${rating.rating}`} title={info.hint}>
        {info.label}
      </span>
    )
  }
  return (
    <div className={`price-rating-card price-rating-card--${rating.rating}`}>
      <span className={`price-rating price-rating--${rating.rating}`}>{info.label}</span>
      <p>
        Средняя цена похожих: <strong>{formatPrice(rating.median_price, rating.currency)}</strong>
      </p>
      <small>{`По ${rating.count} объявлениям этой модели близкого года на AutoBuy`}</small>
    </div>
  )
}

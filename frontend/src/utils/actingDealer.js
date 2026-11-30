// Администратор в кабинете салона: какой салон выбран.
// Хранится в sessionStorage — только в этой вкладке и до её закрытия.
// Права всё равно проверяет бэкенд: заголовок X-Act-As-Dealer принимается только от администратора.
const KEY = 'autobuy:acting-dealer'

export function getActingDealer() {
  try {
    const value = JSON.parse(sessionStorage.getItem(KEY) || 'null')
    return value && value.id ? value : null
  } catch {
    return null
  }
}

export function startActingAsDealer(dealer) {
  sessionStorage.setItem(KEY, JSON.stringify({ id: dealer.id, name: dealer.name, slug: dealer.slug }))
}

export function stopActingAsDealer() {
  sessionStorage.removeItem(KEY)
}

// Плитка салона без логотипа: стабильный цвет и инициалы
export function tileColor(name = '') {
  const palette = ['#1f2937', '#b91c1c', '#1d4ed8', '#047857', '#7c3aed', '#c2410c', '#0f766e']
  const hash = [...name].reduce((sum, ch) => sum + ch.charCodeAt(0), 0)
  return palette[hash % palette.length]
}

export function initials(name = '') {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase()
}

import { Bike, CarFront, Motorbike, Scooter, Truck } from 'lucide-react'

// Виды транспорта (как VehicleType в backend/apps/cars/models.py)
export const VEHICLE_TYPES = [
  { value: 'car', label: 'Авто', single: 'Автомобиль', icon: CarFront },
  { value: 'moto', label: 'Мото и мопеды', single: 'Мото / мопед', icon: Motorbike },
  { value: 'muravey', label: 'Муравьи', single: 'Муравей', icon: Truck },
  { value: 'bicycle', label: 'Велосипеды', single: 'Велосипед', icon: Bike },
  { value: 'scooter', label: 'Самокаты', single: 'Самокат', icon: Scooter },
]

export const VEHICLE_LABELS = Object.fromEntries(VEHICLE_TYPES.map((item) => [item.value, item.single]))

// Какие характеристики есть у вида транспорта
const SPECS = {
  car: { engine: true, engineRequired: true, electricOnly: false, engineVolume: true, transmission: true, transmissionRequired: true, drive: true, body: true, mileage: true, steering: true, vin: true, registration: true },
  moto: { engine: true, engineRequired: true, electricOnly: false, engineVolume: true, transmission: true, transmissionRequired: false, drive: false, body: false, mileage: true, registration: true },
  muravey: { engine: true, engineRequired: true, electricOnly: false, engineVolume: true, transmission: true, transmissionRequired: false, drive: false, body: false, mileage: true, registration: true },
  bicycle: { engine: true, engineRequired: false, electricOnly: true, engineVolume: false, transmission: false, transmissionRequired: false, drive: false, body: false, mileage: false },
  scooter: { engine: true, engineRequired: false, electricOnly: true, engineVolume: false, transmission: false, transmissionRequired: false, drive: false, body: false, mileage: true },
}

export function vehicleSpecs(type) {
  return SPECS[type] || SPECS.car
}

// Документы и условия продажи (как в backend/apps/cars/models.py)
export const STEERING_LABELS = { left: 'Левый', right: 'Правый' }

// null — продавец не указал; true/false — «Да»/«Нет»
export const yesNo = (value) => (value === true ? 'Да' : value === false ? 'Нет' : null)

export const PRICE_RATING = {
  good: { label: 'Хорошая цена', hint: 'Дешевле похожих объявлений' },
  fair: { label: 'Цена в рынке', hint: 'Как у похожих объявлений' },
  high: { label: 'Выше рынка', hint: 'Дороже похожих объявлений' },
}

import { api as createApi } from '../api'

export async function initializeTelegram() {
  const tg = window.Telegram.WebApp
  tg.ready(); tg.expand()
  const initData = tg.initData || tg.initDataUnsafe
  const response = await createApi('').post('auth/telegram/', { telegram_init_data: initData })
  return response.data.access
}
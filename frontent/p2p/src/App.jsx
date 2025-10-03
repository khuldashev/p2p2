import { useEffect, useState } from 'react'
import TreesPage from './pages/TreesPage'
import { initializeTelegram } from './components/TelegramAuth'

function App() {
  const [token, setToken] = useState(null)
  useEffect(() => {
    initializeTelegram().then(jwt => setToken(jwt))
  }, [])
  if (!token) return <div className="flex justify-center items-center h-screen">Авторизация...</div>
  return (
    <div className="max-w-2xl mx-auto p-4">
      <h1 className="text-3xl font-bold mb-6 text-center">Crypto Farm 🌿</h1>
      <TreesPage token={token} />
    </div>
  )
}
export default App

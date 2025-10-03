import { useEffect, useState } from 'react'
import { api } from '../api'

export default function TreesPage({ token }) {
  const [trees, setTrees] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api(token).get('trees/')
      .then(res => setTrees(res.data))
      .catch(err => console.error(err))
      .finally(() => setLoading(false))
  }, [token])

  const handleWater = id => {
    api(token).post(`trees/${id}/water/`)
      .then(() => setTrees(trees.map(t => t.id === id ? { ...t, level: t.level } : t)))
      .catch(err => console.error(err))
  }

  if (loading) return <div>Загрузка...</div>

  return (
    <ul className="space-y-3">
      {trees.map(tree => (
        <li key={tree.id} className="p-4 border rounded flex justify-between items-center">
          <div>
            <div>ID: {tree.id}</div>
            <div>Уровень: {tree.level}</div>
          </div>
          <button
            onClick={() => handleWater(tree.id)}
            className="px-3 py-1 bg-green-500 text-white rounded"
          >Полить</button>
        </li>
      ))}
    </ul>
  )
}
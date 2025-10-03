import { useEffect, useState } from 'react'
import { api } from '../api'

export function TransactionsPage({ token }) {
  const [txs, setTxs] = useState([])
  useEffect(() => {
    api(token).get('transactions/')
      .then(res => setTxs(res.data.results))
      .catch(console.error)
  }, [token])

  return (
    <ul className="space-y-1 text-sm">
      {txs.map(t => (
        <li key={t.id}>{t.timestamp}: {t.type} {t.amount} {t.currency}</li>
      ))}
    </ul>
  )
}
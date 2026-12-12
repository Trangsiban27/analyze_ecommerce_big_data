import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { AnalyticsRoadmapPage } from './pages/AnalyticsRoadmapPage'
import { DashboardPage } from './pages/DashboardPage'
import { OrderDetailPage } from './pages/OrderDetailPage'
import { OrdersPage } from './pages/OrdersPage'
import { QualityPage } from './pages/QualityPage'
import { SparkHistoryPage } from './pages/SparkHistoryPage'
import { SparkSqlPage } from './pages/SparkSqlPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
    },
  },
})

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/orders" element={<OrdersPage />} />
            <Route path="/orders/:orderId" element={<OrderDetailPage />} />
            <Route path="/spark-sql" element={<SparkSqlPage />} />
            <Route path="/spark-ui" element={<SparkHistoryPage />} />
            <Route path="/spark-ui/:appId" element={<SparkHistoryPage />} />
            <Route path="/quality" element={<QualityPage />} />
            <Route path="/analytics" element={<Navigate to="/analytics/ml-r" replace />} />
            <Route path="/analytics/:section" element={<AnalyticsRoadmapPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

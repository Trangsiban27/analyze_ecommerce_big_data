import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { COMMERCE } from './api/commerce'
import { AppShell } from './components/AppShell'
import { RequireAdmin, RequireResearcher } from './components/RoleGuards'
import { AuthProvider } from './context/AuthContext'
import { AnalyticsRoadmapPage } from './pages/AnalyticsRoadmapPage'
import { DashboardPage } from './pages/DashboardPage'
import { CommerceCustomersPage, CommerceMonitoringPage, CommerceOrderPage, CommerceOrdersPage, CommerceProductsPage, CommerceRiskPage } from './pages/CommerceAdminPages'
import { LoginPage } from './pages/LoginPage'
import { OrderDetailPage } from './pages/OrderDetailPage'
import { OrdersPage } from './pages/OrdersPage'
import { QualityPage } from './pages/QualityPage'
import { ResearchOverviewPage } from './pages/ResearchOverviewPage'
import { ShopPortalPage } from './pages/ShopPortalPage'
import { SparkHistoryPage } from './pages/SparkHistoryPage'
import { SparkSqlPage } from './pages/SparkSqlPage'
import { SourceManifestReviewPage } from './pages/SourceManifestReviewPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
    },
  },
})

function AdminRoutes() {
  return (
    <RequireAdmin>
      <AppShell>
        <Routes>
          <Route path="/" element={COMMERCE ? <Navigate to="/catalog" replace /> : <DashboardPage />} />
          <Route path="/admin" element={<Navigate to="/" replace />} />
          {COMMERCE && <Route path="/catalog" element={<CommerceProductsPage />} />}
          {COMMERCE && <Route path="/customers" element={<CommerceCustomersPage />} />}
          {COMMERCE && <Route path="/commerce-orders" element={<CommerceOrdersPage />} />}
          {COMMERCE && <Route path="/commerce-orders/:orderId" element={<CommerceOrderPage />} />}
          {COMMERCE && <Route path="/commerce-risk" element={<CommerceRiskPage />} />}
          {COMMERCE && <Route path="/commerce-monitoring" element={<CommerceMonitoringPage />} />}
          {COMMERCE && <Route path="/source-review" element={<SourceManifestReviewPage />} />}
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
    </RequireAdmin>
  )
}

function ResearchRoutes() {
  return (
    <RequireResearcher>
      <AppShell workspace="research">
        <Routes>
          <Route index element={<Navigate to="/research/dashboard" replace />} />
          <Route path="dashboard" element={<ResearchOverviewPage />} />
          <Route path="analytics" element={<Navigate to="/research/analytics/ml-r" replace />} />
          <Route path="orders" element={<OrdersPage />} />
          <Route path="orders/:orderId" element={<OrderDetailPage detailReference />} />
          <Route path="analytics/:section" element={<AnalyticsRoadmapPage />} />
          <Route path="*" element={<Navigate to="/research/analytics/ml-r" replace />} />
        </Routes>
      </AppShell>
    </RequireResearcher>
  )
}

export default function App() {
  const onCanonicalLogin = COMMERCE && window.location.pathname === '/login'
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter basename={COMMERCE && !onCanonicalLogin ? '/admin' : undefined}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            {!COMMERCE && <Route path="/shop/*" element={<ShopPortalPage />} />}
            <Route path="/research/*" element={<ResearchRoutes />} />
            <Route path="/*" element={<AdminRoutes />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}

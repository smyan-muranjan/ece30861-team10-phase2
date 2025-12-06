import { Routes, Route } from 'react-router-dom'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import ArtifactsList from './pages/ArtifactsList'
import ArtifactDetail from './pages/ArtifactDetail'
import ArtifactUpload from './pages/ArtifactUpload'
import HealthDashboard from './pages/HealthDashboard'
import Search from './pages/Search'
import LineageTest from './pages/LineageTest'

function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/artifacts" element={<ArtifactsList />} />
        <Route path="/artifacts/:type/:id" element={<ArtifactDetail />} />
        <Route path="/upload" element={<ArtifactUpload />} />
        <Route path="/health" element={<HealthDashboard />} />
        <Route path="/search" element={<Search />} />
        <Route path="/test/lineage" element={<LineageTest />} />
      </Routes>
    </Layout>
  )
}

export default App



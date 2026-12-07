import { Routes, Route, Navigate } from 'react-router-dom'
import AppLayout from './components/layout/AppLayout'
import WelcomePage from './pages/WelcomePage'
import Stage1Page from './pages/Stage1Page'
import Stage2Page from './pages/Stage2Page'
import Stage3Page from './pages/Stage3Page'
import Stage4Page from './pages/Stage4Page'
import Stage5Page from './pages/Stage5Page'


function App() {
  return (
    <Routes>
      <Route path="/" element={<AppLayout />}>
        <Route index element={<WelcomePage />} />
        <Route path="stage/1" element={<Stage1Page />} />
        <Route path="stage/2" element={<Stage2Page />} />
        <Route path="stage/3" element={<Stage3Page />} />
        <Route path="stage/4" element={<Stage4Page />} />
        <Route path="stage/5" element={<Stage5Page />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default App

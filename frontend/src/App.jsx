import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';

import Layout from './components/Layout';
import AdminLayout from './components/AdminLayout';
import Dashboard from './pages/Dashboard';
import PatientRegistration from './pages/PatientRegistration';
import PatientHistory from './pages/PatientHistory';
import Prediction from './pages/Prediction';
import ReportViewer from './pages/ReportViewer';
import Settings from './pages/Settings';
import AdminDoctors from './pages/AdminDoctors';
import NotFound from './pages/NotFound';
import Login from './pages/Login';

// Protect routes requiring authentication
const ProtectedRoute = ({ children }) => {
  const { isAuthenticated } = useAuth();
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return children;
};

// Strict Admin route guard — rejects non-admin users
const AdminRoute = ({ children }) => {
  const { isAuthenticated, user } = useAuth();
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  if (user?.role !== 'admin') {
    return <Navigate to="/dashboard" replace />;
  }
  return children;
};

// Strict Doctor route guard — redirects admin to admin portal
const DoctorRoute = ({ children }) => {
  const { isAuthenticated, user } = useAuth();
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  if (user?.role === 'admin') {
    return <Navigate to="/admin/doctors" replace />;
  }
  return children;
};

function AppRoutes() {
  const { isAuthenticated, user } = useAuth();
  const defaultAuthRedirect = user?.role === 'admin' ? '/admin/doctors' : '/dashboard';

  return (
    <Routes>
      {/* Root & Auth Routes */}
      <Route path="/" element={<Navigate to={isAuthenticated ? defaultAuthRedirect : "/login"} replace />} />
      <Route path="/login" element={isAuthenticated ? <Navigate to={defaultAuthRedirect} replace /> : <Login />} />

      {/* Physician Routes */}
      <Route path="/" element={<DoctorRoute><Layout /></DoctorRoute>}>
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="predict" element={<Prediction />} />
        <Route path="patient/new" element={<PatientRegistration />} />
        <Route path="patients" element={<PatientHistory />} />
        <Route path="reports" element={<ReportViewer />} />
        <Route path="settings" element={<Settings />} />
      </Route>

      {/* Hospital Administrator Routes */}
      <Route path="/admin" element={<AdminRoute><AdminLayout /></AdminRoute>}>
        <Route path="doctors" element={<AdminDoctors />} />
      </Route>

      {/* 404 Catch-All */}
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <ThemeProvider>
        <AuthProvider>
          <Toaster
            position="top-right"
            toastOptions={{
              duration: 4000,
              style: {
                background: '#0F172A',
                color: '#F8FAFC',
                borderRadius: '12px',
                border: '1px solid #334155',
                fontSize: '13px',
                fontWeight: '600',
              },
            }}
          />
          <AppRoutes />
        </AuthProvider>
      </ThemeProvider>
    </BrowserRouter>
  );
}

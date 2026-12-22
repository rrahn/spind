import React, { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Navigate, RouterProvider, createBrowserRouter } from 'react-router-dom';

import ErrorPage from './components/ErrorPage';
import RegisterPage from './pages/parent/RegisterPage';
import VerifyEmailPage from './pages/parent/VerifyEmailPage';
import AccountPage from './pages/parent/AccountPage';
import LoginPage from './pages/parent/LoginPage';
import BookingSummaryPage from './pages/parent/BookingSummaryPage';
import LockerPickerPage from './pages/parent/LockerPickerPage';
import TestPaymentPage from './pages/parent/TestPaymentPage';
import { TEST_PAYMENT_PATH } from './pages/parent/checkout';

const router = createBrowserRouter([  // This is the router configuration
  { path: "/", element: <Navigate to="/konto" replace />, errorElement: <ErrorPage /> },
  { path: "/registrieren", element: <RegisterPage />, errorElement: <ErrorPage /> },
  { path: "/registrieren/bestaetigen", element: <VerifyEmailPage />, errorElement: <ErrorPage /> },
  { path: "/anmelden", element: <LoginPage />, errorElement: <ErrorPage /> },
  { path: "/konto", element: <AccountPage />, errorElement: <ErrorPage /> },
  { path: "/konto/schliessfach/:pupilId", element: <LockerPickerPage />, errorElement: <ErrorPage /> },
  { path: "/konto/schliessfach/:pupilId/zusammenfassung", element: <BookingSummaryPage />, errorElement: <ErrorPage /> },
  { path: TEST_PAYMENT_PATH, element: <TestPaymentPage />, errorElement: <ErrorPage /> },
], {
  // basename: "/Schliessfaecher", // This is the base URL of the app.
});

const container = document.getElementById('root');
const root = createRoot(container!); // createRoot(container!) if you use TypeScript
root.render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>
);

// Hot Module Replacement from @types/webpack-env plugin
if (module.hot) {
  module.hot.accept();
}

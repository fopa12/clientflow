import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import Account from "./pages/Account";
import Contact from "./pages/Contact";
import Contacts from "./pages/Contacts";
import Deals from "./pages/Deals";
import Emails from "./pages/Emails";
import Links from "./pages/Links";
import Login from "./pages/Login";
import Tasks from "./pages/Tasks";
import Team from "./pages/Team";
import Today from "./pages/Today";

export default function App() {
  const { user, loading, isManager } = useAuth();
  if (loading) return <div className="splash" aria-busy="true"><img src="/logo.png" alt="Kamershoes" /></div>;
  if (!user) return <Login />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Today />} />
        <Route path="clients" element={<Contacts />} />
        <Route path="clients/:id" element={<Contact />} />
        <Route path="ventes" element={<Deals />} />
        <Route path="taches" element={<Tasks />} />
        <Route path="compte" element={<Account />} />
        {/* Le serveur vérifie aussi ces droits : masquer un écran ne suffit pas */}
        {isManager && <Route path="emails" element={<Emails />} />}
        {isManager && <Route path="achats" element={<Links />} />}
        {user.role === "admin" && <Route path="equipe" element={<Team />} />}
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

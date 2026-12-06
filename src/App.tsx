import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { PWAInstallPrompt } from "@/components/pwa/PWAInstallPrompt";
import { ChatWidget } from "@/components/chat/ChatWidget";
import Index from "./pages/Index";
import Marketplace from "./pages/Marketplace";
import FundedProperties from "./pages/FundedProperties";
import PropertyDetail from "./pages/PropertyDetail";
import Dashboard from "./pages/Dashboard";
import SecondaryMarket from "./pages/SecondaryMarket";
import Auth from "./pages/Auth";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import VerifyEmail from "./pages/VerifyEmail";
import RegisterRole from "./pages/RegisterRole";
import NotFound from "./pages/NotFound";
import Portfolio from "./pages/Portfolio";
import Wallet from "./pages/Wallet";
import Distributions from "./pages/Distributions";
import Installments from "./pages/Installments";
import OwnerDashboard from "./pages/OwnerDashboard";
import OwnerAssets from "./pages/OwnerAssets";
import OwnerAssetDetail from "./pages/OwnerAssetDetail";
import OwnerReports from "./pages/OwnerReports";
import Reports from "./pages/Reports";
import Documents from "./pages/Documents";
import Cards from "./pages/Cards";
import OwnerDocuments from "./pages/OwnerDocuments";
import OwnerWallet from "./pages/OwnerWallet";
import Messages from "./pages/Messages";
import Notifications from "./pages/Notifications";
import Support from "./pages/Support";
import HowItWorks from "./pages/HowItWorks";
import About from "./pages/About";
import Fees from "./pages/Fees";
import ExitMechanism from "./pages/ExitMechanism";
import Compliance from "./pages/Compliance";
import Settings from "./pages/Settings";
import Kyc from "./pages/Kyc";
import RoleApply from "./pages/RoleApply";
import SubmitProperty from "./pages/SubmitProperty";
import StrategicPartners from "./pages/StrategicPartners";
import Listings from "./pages/Listings";
import BrokerReports from "./pages/BrokerReports";
import BrokerWallet from "./pages/BrokerWallet";
import BrokerVerification from "./pages/BrokerVerification";
import VerificationCenter from "./pages/VerificationCenter";
import InheritanceClaim from "./pages/InheritanceClaim";
import Transfers from "./pages/Transfers";
import BrokerAuthorization from "./pages/BrokerAuthorization";
import Referrals from "./pages/Referrals";
import Commissions from "./pages/Commissions";
import PublicReports from "./pages/PublicReports";
import PublicAnalytics from "./pages/PublicAnalytics";
import Checkout from "./pages/Checkout";
import Partners from "./pages/Partners";
import PrivacyPolicy from "./pages/PrivacyPolicy";
import TermsConditions from "./pages/TermsConditions";
import Disclaimer from "./pages/Disclaimer";
import Disclosure from "./pages/Disclosure";
import PlatformRules from "./pages/PlatformRules";
import WhitePaper from "./pages/WhitePaper";
import VerifyCertificate from "./pages/VerifyCertificate";
import LiquidityProvider from "./pages/LiquidityProvider";
import LPAssets from "./pages/LPAssets";
import FamilyInvestment from "./pages/FamilyInvestment";
import LPMarket from "./pages/LPMarket";
import Reinvestment from "./pages/Reinvestment";
import Regulation from "./pages/Regulation";
import AuditLog from "./pages/AuditLog";
import FAQ from "./pages/FAQ";
import ProductCategory from "./pages/ProductCategory";
import Products from "./pages/Products";
import ExitsHub from "./pages/ExitsHub";
import InstitutionalPackages from "./pages/InstitutionalPackages";
import DeveloperHub from "./pages/DeveloperHub";
import InvestorRelations from "./pages/InvestorRelations";
import ReferralCapture from "./pages/ReferralCapture";
import { controlRoutes } from "./control/routes";

/** The public site's floating widgets stay out of the staff Control Center. */
function SiteWidgets() {
  const { pathname } = useLocation();
  if (pathname.startsWith("/control")) return null;
  return (
    <>
      <PWAInstallPrompt />
      <ChatWidget />
    </>
  );
}

const queryClient = new QueryClient();

const App = () => (
  <QueryClientProvider client={queryClient}>
    <TooltipProvider>
      <Toaster />
      <Sonner />
      <BrowserRouter>
        <SiteWidgets />
        <Routes>
          <Route path="/" element={<Index />} />
          <Route path="/marketplace" element={<Marketplace />} />
          <Route path="/products" element={<Products />} />
          <Route path="/products/:slug" element={<ProductCategory />} />
          <Route path="/funded-properties" element={<FundedProperties />} />
          <Route path="/property/:id" element={<PropertyDetail />} />
          <Route path="/checkout" element={<Checkout />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/portfolio" element={<Portfolio />} />
          <Route path="/reinvestment" element={<Reinvestment />} />
          <Route path="/wallet" element={<Wallet />} />
          <Route path="/distributions" element={<Distributions />} />
          <Route path="/installments" element={<Installments />} />
          <Route path="/secondary-market" element={<SecondaryMarket />} />
          <Route path="/public-reports" element={<PublicReports />} />
          <Route path="/public-analytics" element={<PublicAnalytics />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/documents" element={<Documents />} />
          <Route path="/cards" element={<Cards />} />
          <Route path="/notifications" element={<Notifications />} />
          <Route path="/support" element={<Support />} />
          <Route path="/auth" element={<Auth />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route path="/verify-email" element={<VerifyEmail />} />
          <Route path="/register" element={<RegisterRole />} />
          {/* Broker referral landing (Phase 12 Wave A): stash code → registration. */}
          <Route path="/ref/:code" element={<ReferralCapture />} />
          <Route path="/my-assets" element={<OwnerDashboard />} />
          <Route path="/owner-assets" element={<OwnerAssets />} />
          <Route path="/owner-assets/:slug" element={<OwnerAssetDetail />} />
          <Route path="/owner-reports" element={<OwnerReports />} />
          <Route path="/owner-wallet" element={<OwnerWallet />} />
          <Route path="/owner-documents" element={<OwnerDocuments />} />
          {/* Owner-only nav item — honest "Coming soon" placeholder (no messaging backend yet). */}
          <Route path="/messages" element={<Messages />} />
          <Route path="/asset-validation" element={<OwnerReports />} />
          <Route path="/submit-property" element={<SubmitProperty />} />
          {/* Broker onboarding/verification — apply + identity KYC + professional licence
              (admin-approved). The one reachable place a broker completes activation; its
              card also holds the approved broker's referral link. */}
          <Route path="/broker-verification" element={<BrokerVerification />} />
          {/* The old broker "hub" was superseded by the real Listings/Referrals/Commissions
              pages; send the orphan /broker-dashboard to verification — no dead route, no
              404 for old links/notifications that pointed here. */}
          <Route path="/broker-dashboard" element={<Navigate to="/broker-verification" replace />} />
          {/* Verification Center — BRX certificates are verified here by their QR code
              (/verify/:code); the designated partners, the Wyoming SPV / digital asset
              registries and the Capimax Trust gateway (www.capimax.pro) cover the rest. */}
          <Route path="/verification-center" element={<VerificationCenter />} />
          <Route path="/inheritance-claim" element={<InheritanceClaim />} />
          <Route path="/transfers" element={<Transfers />} />
          <Route path="/broker-authorization/:token" element={<BrokerAuthorization />} />
          <Route path="/listings" element={<Listings />} />
          <Route path="/referrals" element={<Referrals />} />
          <Route path="/commissions" element={<Commissions />} />
          {/* Broker-only nav item — real commission/per-property reports (was a broken link). */}
          <Route path="/broker-reports" element={<BrokerReports />} />
          {/* Broker wallet — standalone Wallet page (client note 18); Commissions page kept. */}
          <Route path="/broker-wallet" element={<BrokerWallet />} />
          <Route path="/how-it-works" element={<HowItWorks />} />
          <Route path="/about" element={<About />} />
          <Route path="/fees" element={<Fees />} />
          <Route path="/exit-mechanism" element={<ExitMechanism />} />
          <Route path="/compliance" element={<Compliance />} />
          <Route path="/regulation" element={<Regulation />} />
          <Route path="/audit-log" element={<AuditLog />} />
          <Route path="/faq" element={<FAQ />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/kyc" element={<Kyc />} />
          <Route path="/roles/apply/:role" element={<RoleApply />} />
          <Route path="/liquidity-dashboard" element={<Navigate to="/liquidity-provider" replace />} />
          <Route path="/strategic-partners" element={<StrategicPartners />} />
          <Route path="/partners" element={<Partners />} />
          <Route path="/privacy-policy" element={<PrivacyPolicy />} />
          <Route path="/terms-conditions" element={<TermsConditions />} />
          <Route path="/disclaimer" element={<Disclaimer />} />
          <Route path="/disclosure" element={<Disclosure />} />
          <Route path="/platform-rules" element={<PlatformRules />} />
          <Route path="/white-paper" element={<WhitePaper />} />
          <Route path="/verify/:code" element={<VerifyCertificate />} />
          <Route path="/liquidity-provider" element={<LiquidityProvider />} />
          <Route path="/family-investment" element={<FamilyInvestment />} />
          <Route path="/lp-market" element={<LPMarket />} />
          <Route path="/lp-assets" element={<LPAssets />} />
          <Route path="/exits-hub" element={<ExitsHub />} />
          <Route path="/institutional" element={<InstitutionalPackages />} />
          <Route path="/developers" element={<DeveloperHub />} />
          <Route path="/investor-relations" element={<InvestorRelations />} />
          {/* Staff Control Center (/control/*) */}
          {controlRoutes}
          {/* ADD ALL CUSTOM ROUTES ABOVE THE CATCH-ALL "*" ROUTE */}
          <Route path="*" element={<NotFound />} />
        </Routes>
      </BrowserRouter>
    </TooltipProvider>
  </QueryClientProvider>
);

export default App;


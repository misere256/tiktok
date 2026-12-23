import { lazy, Suspense } from "react";
import ReadyClips from "./components/ReadyClips";
import Sidebar from "./components/Sidebar";
import LibraryPage from "./pages/LibraryPage";
import ProjectsPage from "./pages/ProjectsPage";
import SearchPage from "./pages/SearchPage";
import VideoPage from "./pages/VideoPage";
import { Loading } from "./studio/ui";
import { useRoute } from "./router";
import { useSystem } from "./system";

// Studio chargé à la demande : la recherche et la découpe s'ouvrent aussi vite qu'avant
const STUDIO_PAGES = {
  styles: lazy(() => import("./pages/studio/StylesPage")),
  texts: lazy(() => import("./pages/studio/TextsPage")),
  scenes: lazy(() => import("./pages/studio/ScenesPage")),
  montages: lazy(() => import("./pages/studio/MontagesPage")),
};
const ClaudePage = lazy(() => import("./pages/studio/ClaudePage"));

export default function App() {
  const route = useRoute();
  const sys = useSystem();
  const [section, ...rest] = route.path;

  let page;
  if (section === "video" && rest.length >= 2) {
    page = <VideoPage key={rest.join("/")} provider={rest[0]} videoId={rest[1]} />;
  } else if (section === "library") {
    const p = route.query.get("project");
    page = <LibraryPage filter={p === "none" ? "none" : Number(p) || null} />;
  } else if (section === "projects") {
    page = <ProjectsPage />;
  } else if (section === "claude") {
    page = <ClaudePage />;
  } else if (section && section in STUDIO_PAGES) {
    const Page = STUDIO_PAGES[section as keyof typeof STUDIO_PAGES];
    page = <Page key={section} id={Number(rest[0]) || null} />;
  } else {
    page = <SearchPage query={route.query.get("q") ?? ""} />;
  }

  return (
    <div className={`layout ${section === "video" ? "editing" : ""}`}>
      <Sidebar section={section ?? "search"} />
      <main className="main"><Suspense fallback={<div className="page"><Loading error={null} /></div>}>{page}</Suspense></main>
      {sys.remote && <ReadyClips />}
    </div>
  );
}

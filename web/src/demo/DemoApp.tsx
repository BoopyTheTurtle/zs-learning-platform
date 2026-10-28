import { useEffect, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { resetDemo } from "./api";
import { resetLearn } from "./learn";
import CommanderPage from "./desk/CommanderPage";
import InstructorPage from "./desk/InstructorPage";
import PilotPage from "./desk/PilotPage";
import MobileShell from "./mobile/MobileShell";
import { Icon, Topo } from "./ui";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "./demo.css";

/**
 * The clickable TCCC/CLS prototype under /demo. It runs on simulated services (api.ts) and
 * needs no sign-in, so it works with the backend down. Real screens replace it page by page.
 */
type Theme = "dark" | "light";

function readTheme(): Theme {
  try {
    return localStorage.getItem("zs.demo.theme") === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export default function DemoApp() {
  const [theme, setTheme] = useState<Theme>(readTheme);
  useEffect(() => {
    try {
      localStorage.setItem("zs.demo.theme", theme);
    } catch {
      // Storage blocked: the choice lasts for this page view.
    }
    document.body.dataset.zsTheme = theme;
    // Canvas strips read their colours once; tell them to redraw.
    requestAnimationFrame(() => window.dispatchEvent(new Event("zs-theme")));
  }, [theme]);
  return (
    <div className="zs" lang="lv" data-theme={theme}>
      <DemoStrip theme={theme} onTheme={() => setTheme(theme === "dark" ? "light" : "dark")} />
      <Routes>
        <Route index element={<Landing />} />
        <Route path="m/*" element={<MobileShell />} />
        <Route path="instruktors" element={<InstructorPage />} />
        <Route path="komandieris" element={<CommanderPage />} />
        <Route path="pilots" element={<PilotPage />} />
        <Route path="*" element={<Navigate to="/demo" replace />} />
      </Routes>
    </div>
  );
}

function DemoStrip({ theme, onTheme }: { theme: Theme; onTheme: () => void }) {
  return (
    <div className="demo-strip" role="note">
      <strong style={{ whiteSpace: "nowrap" }}>PROTOTIPS</strong>
      <nav aria-label="Demonstrācijas lomas">
        <NavLink to="/demo" end>
          Sākums
        </NavLink>
        <NavLink to="/demo/m">Zemessargs</NavLink>
        <NavLink to="/demo/instruktors">Instruktors</NavLink>
        <NavLink to="/demo/komandieris">Komandieris</NavLink>
        <NavLink to="/demo/pilots">Pilota rādītāji</NavLink>
      </nav>
      <button type="button" className="theme-btn" onClick={onTheme} aria-label={theme === "dark" ? "Ieslēgt gaišo režīmu" : "Ieslēgt tumšo režīmu"}>
        {theme === "dark" ? "Gaišs" : "Tumšs"}
      </button>
    </div>
  );
}

function Landing() {
  const navigate = useNavigate();
  const start = (withProfile: boolean) => {
    resetDemo(withProfile);
    resetLearn();
    navigate(withProfile ? "/demo/m" : "/demo/m/sakt");
  };
  return (
    <main className="landing stack-lg">
      <div className="stack">
        <span className="eyebrow">Zemessardze · TCCC / CLS atkārtošana</span>
        <h1 style={{ fontSize: "2.1rem", maxWidth: 720 }}>Īsi, reālistiski treniņi, kas uztur pirmās palīdzības zināšanas starp kursiem</h1>
        <p className="muted" style={{ maxWidth: 680 }}>
          Klikšķināms prototips. Saturs balstās uz trim oficiālajiem LV TCCC moduļiem (3., 4., 6.) ar precīzām slaidu atsaucēm. Atbildes un
          skaidrojumi ir melnraksti, līdz tos apstiprina instruktors. AI, drošība un sinhronizācija šeit ir simulēti.
        </p>
      </div>

      <Topo seed={5} height={64} label="LV_3 · LV_4 · LV_6" />

      <div className="grid-2">
        <section className="card stack">
          <h2>3 minūšu demonstrācija</h2>
          <ol className="demo-path">
            <li>Zemessargs atver lietotni</li>
            <li>Mācībās izlasa nodarbību un pilda testu</li>
            <li>Scenārijā iziet 3 līmeņus un saņem atgriezenisko saiti</li>
            <li>Sākumlapā redz progresu un tēmas, kas jāatkārto</li>
            <li>Instruktors pārskata un apstiprina AI melnrakstu</li>
            <li>Komandiera gatavības pārskats un pilota rādītāji</li>
          </ol>
          <button type="button" className="btn btn-primary btn-block" onClick={() => start(true)}>
            Sākt demonstrāciju <Icon name="arrow" size={18} />
          </button>
          <button type="button" className="btn btn-secondary btn-block" onClick={() => start(false)}>
            Sākt ar reģistrāciju un sākuma testu
          </button>
        </section>

        <section className="card stack">
          <h2>Principi, kas šeit ir redzami</h2>
          <ul className="stack small" style={{ margin: 0, paddingLeft: "1.1rem" }}>
            <li>AI tikai stāsta un citē; lēmumus un atbildes nosaka apstiprināts saturs.</li>
            <li>AI rezultāts ir melnraksts. Publicē tikai cilvēks, un katra darbība nonāk audita žurnālā.</li>
            <li>Valoda: lokāli izvietots latviešu valodas modelis vai līdzvērtīgs; slēgtā režīmā nekas neiziet ārpus tīkla.</li>
            <li>Kursanti ir pseidonīmi; komandieris redz vienības gatavību, nevis rezultātus vai medicīnisku informāciju.</li>
            <li>5. modulis nav saņemts un ir atzīmēts kā nepieejams.</li>
          </ul>
        </section>
      </div>

      <div className="role-grid">
        <RoleCard to="/demo/m" icon="shield" title="Zemessargs" text="Mobilā lietotne: treniņš, atgriezeniskā saite, AI instruktors, progress." />
        <RoleCard to="/demo/instruktors" icon="inbox" title="Instruktors" text="Melnrakstu pārskatīšana, saturs, versijas un audita žurnāls." />
        <RoleCard to="/demo/komandieris" icon="users" title="Komandieris" text="Vienības gatavība, atkārtošanas vajadzība, kavētie uzdevumi." />
        <RoleCard to="/demo/pilots" icon="chart" title="Pilota rādītāji" text="Efektivitātes mērījumi: dalība, atgriešanās, zināšanu noturība." />
      </div>
    </main>
  );
}

function RoleCard({ to, icon, title, text }: { to: string; icon: Parameters<typeof Icon>[0]["name"]; title: string; text: string }) {
  return (
    <Link to={to} className="card card-link stack">
      <span style={{ color: "var(--sand)" }}>
        <Icon name={icon} size={26} />
      </span>
      <h3>{title}</h3>
      <p className="small muted">{text}</p>
    </Link>
  );
}

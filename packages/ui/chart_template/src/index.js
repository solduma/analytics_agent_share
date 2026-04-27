import { Chart, registerables } from "chart.js";
import "chartjs-adapter-date-fns";

// Register all built-in Chart.js components (scales, elements, plugins, etc.)
Chart.register(...registerables);

// Expose globally so ChartJS.jsx can use it after script load
window.Chart = Chart;

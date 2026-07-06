const express = require("express");
const path = require("path");

const app = express();

app.use(
  "/vendor",
  express.static(path.join(__dirname, "node_modules", "chart.js", "dist"))
);
app.use(express.static(path.join(__dirname, "public")));

const PORT = process.env.PORT || 8080;
app.listen(PORT, () => {
  console.log(`Stock dashboard running at http://localhost:${PORT}`);
});

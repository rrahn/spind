const express = require('express');
const path = require('path');
const { mountDjangoProxy } = require('./djangoProxy');

const dev = true;
const port = process.env.PORT || 3000;
const distDir = path.join(__dirname, '..', 'dist');
const publicDir = path.join(__dirname, '..', 'public');

const app = express();

// Must precede body parsing so request streams reach Django untouched.
mountDjangoProxy(app, process.env.DJANGO_URL || 'http://127.0.0.1:8000');

/** In developer mode enable Hot Module Reloading via webpack-hot-middleware and webpack-dev-middleware */
if (dev) {
    // Serve index.html for client-side routes such as /registrieren.
    app.use(require('./dev').apiFallback())
       .use(require('./dev').webpackComp)
       .use(require('./dev').webpackHot);
}

app.use(express.static(distDir)); // Serve the static files from the client app
app.use('/public', express.static(publicDir)); // Serve the static files from the public folder
app.use('/assets', express.static(path.join(publicDir, 'assets'))); // Serve the static files from the assets folder

const server = app.listen(port, () => {
  console.log('######################');
  console.log('App listening on port: ' + port);
  console.log('######################');
});

const gracefulShutdown = () => {
  console.log('######################');
  console.log('Server shutting down...');
  console.log('######################');
  server.close(() => process.exit(0));
  // Long-lived streams such as webpack HMR would otherwise keep close() waiting forever.
  server.closeAllConnections();
};

process.on('SIGINT', gracefulShutdown);
process.on('SIGTERM', gracefulShutdown);
process.on('SIGUSR2', gracefulShutdown); // Sent by nodemon

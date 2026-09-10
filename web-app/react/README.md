# What is this
This is a small React component that appears on the query-trace page, it allows a user to submit target addresses/prefixes by using a country or ASN instead. To update this functionality, you can edit the React and test it, but for production the app has to be production-ified. Here's how you can do either of those things:

### Update and test locally
1. `npm install` 
2. `npm run dev` // browser should automatically open the browser

### To use those new changes in a production-version
1. `npm run build-and-copy` // builds a minimized version, and then copies the new file into `/web-app/public/targetquery-tabs.min.js`.


# React + Vite
This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react/README.md) uses [Babel](https://babeljs.io/) for Fast Refresh
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react-swc) uses [SWC](https://swc.rs/) for Fast Refresh

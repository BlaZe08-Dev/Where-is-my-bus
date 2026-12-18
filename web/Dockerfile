# Dev server image (step 1 creates package.json via the Vite React-TS template). Build context: ./web
FROM node:22-slim
WORKDIR /web
COPY package*.json ./
RUN npm install
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]

declare module "*.css";
/** The bundler turns a picture into a data URL. */
declare module "*.png" {
  const url: string;
  export default url;
}
